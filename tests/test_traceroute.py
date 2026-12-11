"""Unit tests for TracerouteCheck."""

from unittest.mock import MagicMock

from netdiag.checks.traceroute import TracerouteCheck
from netdiag.models import CheckStatus


def test_traceroute_skipped_when_not_installed() -> None:
    adapter = MagicMock()
    adapter.traceroute.return_value = (False, [], "traceroute not installed")
    res = TracerouteCheck().execute(adapter, host="1.1.1.1")
    assert res.status == CheckStatus.SKIPPED


def test_traceroute_pass() -> None:
    adapter = MagicMock()
    adapter.traceroute.return_value = (
        True,
        [
            {"hop": 1, "host": "192.168.1.1", "latency_ms": 1.2},
            {"hop": 2, "host": "1.1.1.1", "latency_ms": 12.5},
        ],
        "1 192.168.1.1 1.2 ms",
    )
    res = TracerouteCheck().execute(adapter, host="1.1.1.1")
    assert res.status == CheckStatus.PASS
    assert res.metrics["hop_count"] == 2
