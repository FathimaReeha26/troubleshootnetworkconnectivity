"""FastAPI application for netdiag (Phase 2 & Phase 3 endpoints)."""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, AsyncGenerator

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from netdiag.checks import get_check
from netdiag.models import CheckResult
from netdiag.runner import DiagnosticRunner
from netdiag.storage import Storage


class RateLimiter:
    """In-memory sliding-window rate limiter per client key."""

    def __init__(self, max_requests: int = 10, window_seconds: float = 10.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(now)
            return True


class _ScanBroker:
    """Thread-safe event buffer for live SSE streaming of scan progress."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        self._done: set[str] = set()

    def init_scan(self, scan_id: str) -> None:
        with self._lock:
            self._events[scan_id] = []

    def publish(self, scan_id: str, event_name: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._events.setdefault(scan_id, []).append((event_name, payload))
            if event_name == "complete":
                self._done.add(scan_id)

    def snapshot(self, scan_id: str, offset: int) -> tuple[list[tuple[str, dict[str, Any]]], bool]:
        with self._lock:
            items = self._events.get(scan_id, [])[offset:]
            done = scan_id in self._done
            return items, done


class ScanRequest(BaseModel):
    include_traceroute: bool = False


class SingleCheckRequest(BaseModel):
    target: str | None = None


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


class _StatusEventBroker:
    """Thread-safe ring buffer for live status-change SSE subscribers."""

    def __init__(self, maxlen: int = 200) -> None:
        self._lock = threading.Lock()
        self._events: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._seq = 0

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._seq += 1
            self._events.append({"_seq": self._seq, **event})

    def since(self, last_seq: int) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            new_items = [e for e in self._events if e["_seq"] > last_seq]
            return new_items, self._seq


def create_app(
    runner: DiagnosticRunner | None = None,
    storage: Storage | None = None,
    rate_limiter: RateLimiter | None = None,
    auth_token: str | None = None,
    sampler: Any | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        if sampler is not None:
            sampler.start()
        try:
            yield
        finally:
            if sampler is not None:
                sampler.stop()

    app = FastAPI(title="netdiag API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    diag_runner = runner or DiagnosticRunner()
    db = storage or Storage()
    limiter = rate_limiter or RateLimiter(max_requests=10, window_seconds=10.0)
    broker = _ScanBroker()
    status_broker = _StatusEventBroker()

    app.state.runner = diag_runner
    app.state.storage = db
    app.state.rate_limiter = limiter
    app.state.broker = broker
    app.state.status_broker = status_broker

    def require_auth(request: Request) -> None:
        if not auth_token:
            return
        header = request.headers.get("Authorization", "")
        if header != f"Bearer {auth_token}":
            raise HTTPException(status_code=401, detail="Unauthorized")

    def enforce_rate_limit(request: Request) -> None:
        client_ip = request.client.host if request.client else "unknown"
        if not limiter.allow(client_ip):
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded. Please wait before starting another scan.",
            )

    @app.get("/health", dependencies=[Depends(require_auth)])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/scans", status_code=202, dependencies=[Depends(require_auth), Depends(enforce_rate_limit)])
    def start_scan(body: ScanRequest | None = None) -> dict[str, str]:
        scan_id = uuid.uuid4().hex[:12]
        include_traceroute = body.include_traceroute if body else False
        db.create_scan(scan_id)
        broker.init_scan(scan_id)

        def _worker() -> None:
            def _on_result(res: CheckResult) -> None:
                payload = res.to_dict()
                db.save_check_result(scan_id, payload)
                broker.publish(scan_id, "check", payload)

            report = diag_runner.run_all(
                include_traceroute=include_traceroute,
                on_result=_on_result,
            )
            report_dict = report.to_dict()
            db.complete_scan(scan_id, report_dict)
            broker.publish(scan_id, "complete", report_dict)

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        return {"scan_id": scan_id, "status": "running"}

    @app.get("/scans/{scan_id}", dependencies=[Depends(require_auth)])
    def get_scan(scan_id: str) -> dict[str, Any]:
        scan = db.get_scan(scan_id)
        if scan is None:
            raise HTTPException(status_code=404, detail=f"Scan '{scan_id}' not found")
        return scan

    @app.get("/scans/{scan_id}/events", dependencies=[Depends(require_auth)])
    async def stream_scan_events(scan_id: str) -> StreamingResponse:
        scan = db.get_scan(scan_id)
        if scan is None:
            raise HTTPException(status_code=404, detail=f"Scan '{scan_id}' not found")

        async def _event_stream() -> AsyncGenerator[str, None]:
            if scan["status"] == "completed":
                for res in scan["results"]:
                    yield _format_sse("check", res)
                yield _format_sse("complete", scan)
                return

            offset = 0
            while True:
                items, done = broker.snapshot(scan_id, offset)
                for event_name, payload in items:
                    yield _format_sse(event_name, payload)
                    offset += 1
                if done:
                    break
                await asyncio.sleep(0.05)

        return StreamingResponse(_event_stream(), media_type="text/event-stream")

    @app.post("/checks/{name}", dependencies=[Depends(require_auth), Depends(enforce_rate_limit)])
    def run_single_check(
        name: str,
        body: SingleCheckRequest | None = None,
        target: str | None = Query(default=None),
    ) -> dict[str, Any]:
        try:
            chk = get_check(name)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        resolved_target = (body.target if body else None) or target
        kwargs: dict[str, Any] = {}
        if resolved_target:
            if chk.name == "http":
                kwargs["url"] = resolved_target
            elif chk.name == "dns":
                kwargs["domains"] = [resolved_target]
            else:
                kwargs["target"] = resolved_target
                kwargs["host"] = resolved_target

        res = diag_runner.run_single(chk.name, **kwargs)
        return res.to_dict()

    @app.get("/history", dependencies=[Depends(require_auth)])
    def get_history(
        limit: int = Query(default=50, ge=1, le=200),
        status: str | None = Query(default=None),
    ) -> dict[str, Any]:
        scans = db.list_scans(limit=limit, status_filter=status)
        return {"scans": scans, "count": len(scans)}

    @app.get("/metrics/latest", dependencies=[Depends(require_auth)])
    def get_latest_metrics() -> dict[str, Any]:
        return {"metrics": db.get_latest_metrics()}

    @app.get("/metrics/series", dependencies=[Depends(require_auth)])
    def get_metric_series(
        metric: str = Query(..., min_length=1),
        since: str | None = Query(default=None),
        limit: int = Query(default=500, ge=1, le=2000),
    ) -> dict[str, Any]:
        since_dt: datetime | None = None
        if since:
            try:
                since_dt = datetime.fromisoformat(since.replace("Z", "+00:00"))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid ISO timestamp for 'since': {since}") from exc
        series = db.get_metric_series(metric=metric, since=since_dt, limit=limit)
        return {"metric": metric, "series": series, "count": len(series)}

    @app.get("/events/history", dependencies=[Depends(require_auth)])
    def get_status_event_history(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        events = db.list_status_events(limit=limit)
        return {"events": events, "count": len(events)}

    @app.get("/events", dependencies=[Depends(require_auth)])
    async def stream_status_events(follow: bool = Query(default=True)) -> StreamingResponse:
        async def _stream() -> AsyncGenerator[str, None]:
            initial = list(reversed(db.list_status_events(limit=20)))
            for ev in initial:
                yield _format_sse("status_change", ev)
            if not follow:
                return
            _, last_seq = status_broker.since(0)
            while True:
                items, last_seq = status_broker.since(last_seq)
                for ev in items:
                    clean = {k: v for k, v in ev.items() if k != "_seq"}
                    yield _format_sse("status_change", clean)
                await asyncio.sleep(0.2)

        return StreamingResponse(_stream(), media_type="text/event-stream")

    return app
