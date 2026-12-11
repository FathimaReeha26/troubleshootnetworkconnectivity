"""API endpoint tests using FastAPI TestClient."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from netdiag.api.app import RateLimiter, create_app
from netdiag.checks.base import BaseCheck
from netdiag.cli import main
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter
from netdiag.runner import DiagnosticRunner
from netdiag.storage import Storage


class _StubCheck(BaseCheck):
    def __init__(self, name: str, status: CheckStatus = CheckStatus.PASS) -> None:
        self.name = name
        self._status = status

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        return CheckResult(
            name=self.name,
            status=self._status,
            metrics={"target": kwargs.get("url") or kwargs.get("target")},
            message=f"{self.name} {self._status.value}",
        )


def _make_test_app(
    tmp_path: Path,
    rate_limiter: RateLimiter | None = None,
    auth_token: str | None = None,
) -> tuple[TestClient, Storage]:
    checks = {
        name: _StubCheck(name)
        for name in (
            "interfaces",
            "gateway",
            "ip_reachability",
            "dns",
            "routing_mtu",
            "http",
            "proxy_vpn",
            "traceroute",
        )
    }
    runner = DiagnosticRunner(adapter=MagicMock(), checks=checks)
    storage = Storage(tmp_path / "api.db")
    app = create_app(
        runner=runner,
        storage=storage,
        rate_limiter=rate_limiter,
        auth_token=auth_token,
    )
    return TestClient(app), storage


def test_post_scan_get_scan_sse_and_history(tmp_path: Path) -> None:
    client, storage = _make_test_app(tmp_path)
    try:
        resp = client.post("/scans", json={"include_traceroute": False})
        assert resp.status_code == 202
        scan_id = resp.json()["scan_id"]

        # Wait briefly for background scan thread to finish
        for _ in range(30):
            scan_resp = client.get(f"/scans/{scan_id}")
            assert scan_resp.status_code == 200
            if scan_resp.json()["status"] == "completed":
                break
            time.sleep(0.05)

        data = scan_resp.json()
        assert data["status"] == "completed"
        assert len(data["results"]) == 7

        sse = client.get(f"/scans/{scan_id}/events")
        assert sse.status_code == 200
        assert "event: check" in sse.text
        assert "event: complete" in sse.text

        hist = client.get("/history")
        assert hist.status_code == 200
        assert hist.json()["count"] == 1
    finally:
        storage.close()


def test_single_check_and_no_fix_endpoint(tmp_path: Path) -> None:
    client, storage = _make_test_app(tmp_path)
    try:
        res = client.post("/checks/http", json={"target": "https://example.org"})
        assert res.status_code == 200
        assert res.json()["name"] == "http"
        assert res.json()["metrics"]["target"] == "https://example.org"

        missing = client.post("/checks/nonexistent")
        assert missing.status_code == 404

        fix = client.post("/fix/dns")
        assert fix.status_code == 404
    finally:
        storage.close()


def test_rate_limiting(tmp_path: Path) -> None:
    limiter = RateLimiter(max_requests=2, window_seconds=60.0)
    client, storage = _make_test_app(tmp_path, rate_limiter=limiter)
    try:
        assert client.post("/checks/dns").status_code == 200
        assert client.post("/checks/dns").status_code == 200
        assert client.post("/checks/dns").status_code == 429
    finally:
        storage.close()


def test_auth_required_when_configured_and_cli_serve_guard(tmp_path: Path) -> None:
    client, storage = _make_test_app(tmp_path, auth_token="secret-token")
    try:
        assert client.get("/history").status_code == 401
        assert (
            client.get("/history", headers={"Authorization": "Bearer secret-token"}).status_code
            == 200
        )
    finally:
        storage.close()

    # Binding outside 127.0.0.1 without --auth-token must fail cleanly
    assert main(["serve", "--host", "0.0.0.0"]) == 2


def test_metrics_and_status_events_endpoints(tmp_path: Path) -> None:
    from datetime import datetime, timezone

    client, storage = _make_test_app(tmp_path)
    try:
        t1 = datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 10, 10, 1, 0, tzinfo=timezone.utc)
        storage.insert_sample("gateway_latency_ms", 4.2, "PASS", timestamp=t1)
        storage.insert_sample("gateway_latency_ms", 9.5, "WARN", timestamp=t2)
        storage.record_status_event("gateway", "PASS", "WARN", "High latency", timestamp=t2)

        latest = client.get("/metrics/latest")
        assert latest.status_code == 200
        assert latest.json()["metrics"]["gateway_latency_ms"]["value"] == 9.5

        series = client.get(
            "/metrics/series",
            params={"metric": "gateway_latency_ms", "since": t2.isoformat()},
        )
        assert series.status_code == 200
        assert series.json()["count"] == 1
        assert series.json()["series"][0]["value"] == 9.5

        bad_since = client.get(
            "/metrics/series",
            params={"metric": "gateway_latency_ms", "since": "not-a-date"},
        )
        assert bad_since.status_code == 400

        sse = client.get("/events", params={"follow": "false"})
        assert sse.status_code == 200
        assert "event: status_change" in sse.text
        assert "High latency" in sse.text
    finally:
        storage.close()
