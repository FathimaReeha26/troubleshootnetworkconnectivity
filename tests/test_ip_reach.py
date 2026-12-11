"""Unit tests for IpReachabilityCheck."""

from unittest.mock import MagicMock

from netdiag.checks.ip_reach import IpReachabilityCheck
from netdiag.models import CheckStatus
from netdiag.platform.base import PingStats


def test_ip_reach_pass() -> None:
    adapter = MagicMock()
    adapter.ping.side_effect = [
        PingStats(target="1.1.1.1", reachable=True, transmitted=3, received=3, packet_loss_pct=0.0, avg_latency_ms=10.0),
        PingStats(target="8.8.8.8", reachable=True, transmitted=3, received=3, packet_loss_pct=0.0, avg_latency_ms=20.0),
    ]
    res = IpReachabilityCheck().execute(adapter)
    assert res.status == CheckStatus.PASS
    assert res.metrics["avg_latency_ms"] == 15.0
    assert res.metrics["packet_loss_pct"] == 0.0


def test_ip_reach_partial_warns() -> None:
    adapter = MagicMock()
    adapter.ping.side_effect = [
        PingStats(target="1.1.1.1", reachable=True, transmitted=3, received=3, packet_loss_pct=0.0, avg_latency_ms=10.0),
        PingStats(target="8.8.8.8", reachable=False, transmitted=3, received=0, packet_loss_pct=100.0),
    ]
    res = IpReachabilityCheck().execute(adapter)
    assert res.status == CheckStatus.WARN


def test_ip_reach_all_fail() -> None:
    adapter = MagicMock()
    adapter.ping.return_value = PingStats(
        target="1.1.1.1", reachable=False, transmitted=3, received=0, packet_loss_pct=100.0
    )
    res = IpReachabilityCheck().execute(adapter)
    assert res.status == CheckStatus.FAIL
