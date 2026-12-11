"""Unit tests for BackgroundSampler (with fake clock) and sample pruning."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from netdiag.models import CheckResult, CheckStatus
from netdiag.sampler import BackgroundSampler
from netdiag.storage import Storage


class _FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: Any) -> datetime:
        self.now = self.now + timedelta(**kwargs)
        return self.now


class _MockCheck:
    def __init__(self, results: list[CheckResult]) -> None:
        self._results = list(results)
        self._idx = 0

    def execute(self, adapter: Any, **kwargs: Any) -> CheckResult:
        res = self._results[min(self._idx, len(self._results) - 1)]
        self._idx += 1
        return res


def test_sampler_with_fake_clock_and_status_change_events(tmp_path: Path) -> None:
    db = Storage(tmp_path / "sampler.db")
    try:
        clock = _FakeClock(datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc))
        events: list[dict[str, Any]] = []

        gw_check = _MockCheck(
            [
                CheckResult(
                    name="gateway",
                    status=CheckStatus.PASS,
                    metrics={"latency_ms": 3.5, "packet_loss_pct": 0.0},
                    message="Gateway OK",
                ),
                CheckResult(
                    name="gateway",
                    status=CheckStatus.FAIL,
                    metrics={"latency_ms": None, "packet_loss_pct": 100.0},
                    message="Gateway unreachable",
                ),
            ]
        )
        dns_check = _MockCheck(
            [
                CheckResult(
                    name="dns",
                    status=CheckStatus.PASS,
                    metrics={"system_avg_ms": 14.2, "public_avg_ms": 9.8},
                    message="DNS OK",
                )
            ]
        )

        sampler = BackgroundSampler(
            storage=db,
            adapter=MagicMock(),
            interval_seconds=30.0,
            retention_days=7,
            clock=clock,
            on_status_change=events.append,
            gateway_check=gw_check,  # type: ignore[arg-type]
            dns_check=dns_check,  # type: ignore[arg-type]
        )

        # Sample 1: initial PASS (no status-change event yet)
        sampler.sample_once()
        latest = db.get_latest_metrics()
        assert latest["gateway_latency_ms"]["value"] == 3.5
        assert latest["dns_system_ms"]["value"] == 14.2
        assert latest["dns_public_ms"]["value"] == 9.8
        assert events == []

        # Sample 2: gateway transitions PASS -> FAIL
        clock.advance(seconds=30)
        sampler.sample_once()
        assert len(events) == 1
        assert events[0]["component"] == "gateway"
        assert events[0]["old_status"] == "PASS"
        assert events[0]["new_status"] == "FAIL"

        series = db.get_metric_series("gateway_packet_loss_pct")
        assert len(series) == 2
        assert [p["value"] for p in series] == [0.0, 100.0]
    finally:
        db.close()


def test_sampler_prunes_samples_older_than_retention(tmp_path: Path) -> None:
    db = Storage(tmp_path / "prune.db")
    try:
        clock = _FakeClock(datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc))
        gw_check = _MockCheck(
            [
                CheckResult(
                    name="gateway",
                    status=CheckStatus.PASS,
                    metrics={"latency_ms": 2.0, "packet_loss_pct": 0.0},
                )
            ]
        )
        dns_check = _MockCheck(
            [
                CheckResult(
                    name="dns",
                    status=CheckStatus.PASS,
                    metrics={"system_avg_ms": 10.0, "public_avg_ms": 8.0},
                )
            ]
        )
        sampler = BackgroundSampler(
            storage=db,
            adapter=MagicMock(),
            retention_days=7,
            clock=clock,
            gateway_check=gw_check,  # type: ignore[arg-type]
            dns_check=dns_check,  # type: ignore[arg-type]
        )

        sampler.sample_once()  # Day 0
        clock.advance(days=8)
        sampler.sample_once()  # Day 8 -> Day 0 samples (>7 days old) are pruned

        series = db.get_metric_series("gateway_latency_ms")
        assert len(series) == 1
        assert series[0]["timestamp"] == clock.now.isoformat()
    finally:
        db.close()
