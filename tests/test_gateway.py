"""Unit tests for GatewayCheck with mocked platform adapter."""

from unittest.mock import MagicMock

from netdiag.checks.gateway import GatewayCheck
from netdiag.models import CheckStatus
from netdiag.platform.base import PingStats


def test_gateway_pass() -> None:
    adapter = MagicMock()
    adapter.get_default_gateway.return_value = ("192.168.1.1", "default via 192.168.1.1")
    adapter.ping.return_value = PingStats(
        target="192.168.1.1",
        reachable=True,
        transmitted=3,
        received=3,
        packet_loss_pct=0.0,
        avg_latency_ms=2.1,
        min_latency_ms=1.8,
        max_latency_ms=2.5,
        raw_output="ping ok",
    )

    res = GatewayCheck().execute(adapter)
    assert res.status == CheckStatus.PASS
    assert res.metrics["gateway"] == "192.168.1.1"
    assert res.metrics["latency_ms"] == 2.1
    assert res.metrics["packet_loss_pct"] == 0.0


def test_gateway_missing() -> None:
    adapter = MagicMock()
    adapter.get_default_gateway.return_value = (None, "")

    res = GatewayCheck().execute(adapter)
    assert res.status == CheckStatus.FAIL
    assert "No default gateway" in res.message
    assert res.suggestion


def test_gateway_unreachable() -> None:
    adapter = MagicMock()
    adapter.get_default_gateway.return_value = ("192.168.1.1", "")
    adapter.ping.return_value = PingStats(
        target="192.168.1.1",
        reachable=False,
        transmitted=3,
        received=0,
        packet_loss_pct=100.0,
    )

    res = GatewayCheck().execute(adapter)
    assert res.status == CheckStatus.FAIL
    assert res.metrics["packet_loss_pct"] == 100.0


def test_gateway_partial_loss_warns() -> None:
    adapter = MagicMock()
    adapter.get_default_gateway.return_value = ("192.168.1.1", "")
    adapter.ping.return_value = PingStats(
        target="192.168.1.1",
        reachable=True,
        transmitted=3,
        received=2,
        packet_loss_pct=33.3,
        avg_latency_ms=8.0,
    )

    res = GatewayCheck().execute(adapter)
    assert res.status == CheckStatus.WARN
