"""Opt-in background sampler for gateway ping and DNS lookup metrics."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Callable

from netdiag.checks.dns import DnsCheck
from netdiag.checks.gateway import GatewayCheck
from netdiag.models import CheckResult
from netdiag.platform.base import PlatformAdapter, get_platform_adapter
from netdiag.storage import Storage


def _default_clock() -> datetime:
    return datetime.now(timezone.utc)


class BackgroundSampler:
    """Periodically samples gateway ICMP ping and DNS lookups (no HTTP probes)."""

    def __init__(
        self,
        storage: Storage,
        adapter: PlatformAdapter | None = None,
        interval_seconds: float = 30.0,
        retention_days: int = 7,
        clock: Callable[[], datetime] | None = None,
        on_status_change: Callable[[dict[str, Any]], None] | None = None,
        gateway_check: GatewayCheck | None = None,
        dns_check: DnsCheck | None = None,
    ) -> None:
        self.storage = storage
        self.adapter = adapter or get_platform_adapter()
        self.interval_seconds = interval_seconds
        self.retention_days = retention_days
        self._clock = clock or _default_clock
        self._on_status_change = on_status_change
        self._gateway_check = gateway_check or GatewayCheck()
        self._dns_check = dns_check or DnsCheck()
        self._last_status: dict[str, str] = {}
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _handle_status(self, res: CheckResult, now: datetime) -> None:
        new_status = res.status.value
        old_status = self._last_status.get(res.name)
        if old_status is not None and old_status != new_status:
            event = self.storage.record_status_event(
                component=res.name,
                old_status=old_status,
                new_status=new_status,
                message=res.message,
                timestamp=now,
            )
            if self._on_status_change is not None:
                self._on_status_change(event)
        self._last_status[res.name] = new_status

    def sample_once(self) -> dict[str, CheckResult]:
        """Run one sampling cycle (gateway ping + DNS only) and prune old samples."""
        now = self._clock()

        gw_res = self._gateway_check.execute(self.adapter)
        self.storage.insert_sample(
            metric="gateway_latency_ms",
            value=gw_res.metrics.get("latency_ms"),
            status=gw_res.status.value,
            timestamp=now,
        )
        self.storage.insert_sample(
            metric="gateway_packet_loss_pct",
            value=gw_res.metrics.get("packet_loss_pct"),
            status=gw_res.status.value,
            timestamp=now,
        )
        self._handle_status(gw_res, now)

        dns_res = self._dns_check.execute(self.adapter)
        self.storage.insert_sample(
            metric="dns_system_ms",
            value=dns_res.metrics.get("system_avg_ms"),
            status=dns_res.status.value,
            timestamp=now,
        )
        self.storage.insert_sample(
            metric="dns_public_ms",
            value=dns_res.metrics.get("public_avg_ms"),
            status=dns_res.status.value,
            timestamp=now,
        )
        self._handle_status(dns_res, now)

        self.storage.prune_samples(retention_days=self.retention_days, now=now)
        return {"gateway": gw_res, "dns": dns_res}

    def start(self) -> None:
        """Start the background sampling thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.is_set():
                try:
                    self.sample_once()
                except Exception:  # pragma: no cover - keep sampler alive
                    pass
                if self._stop_event.wait(timeout=self.interval_seconds):
                    break

        self._thread = threading.Thread(target=_loop, daemon=True, name="netdiag-sampler")
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop the background sampling thread."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
