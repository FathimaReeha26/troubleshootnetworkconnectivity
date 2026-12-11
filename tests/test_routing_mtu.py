"""Unit tests for RoutingMtuCheck."""

from unittest.mock import MagicMock

from netdiag.checks.routing_mtu import RoutingMtuCheck
from netdiag.models import CheckStatus
from netdiag.platform.base import PingStats, RouteInfo


def test_routing_mtu_pass() -> None:
    adapter = MagicMock()
    adapter.get_default_route.return_value = RouteInfo(gateway="192.168.1.1", interface="eth0")
    adapter.ping.side_effect = [
        PingStats(target="1.1.1.1", reachable=True, transmitted=2, received=2, packet_loss_pct=0.0),
        PingStats(target="1.1.1.1", reachable=True, transmitted=2, received=2, packet_loss_pct=0.0),
    ]
    res = RoutingMtuCheck().execute(adapter)
    assert res.status == CheckStatus.PASS
    assert res.metrics["large_df_ok"] is True


def test_routing_mtu_large_packet_fails_warns() -> None:
    adapter = MagicMock()
    adapter.get_default_route.return_value = RouteInfo(gateway="192.168.1.1", interface="tun0")
    adapter.ping.side_effect = [
        PingStats(target="1.1.1.1", reachable=True, transmitted=2, received=2, packet_loss_pct=0.0),
        PingStats(target="1.1.1.1", reachable=False, transmitted=2, received=0, packet_loss_pct=100.0),
    ]
    res = RoutingMtuCheck().execute(adapter)
    assert res.status == CheckStatus.WARN
    assert res.metrics["small_df_ok"] is True
    assert res.metrics["large_df_ok"] is False


def test_routing_mtu_no_route_fails() -> None:
    adapter = MagicMock()
    adapter.get_default_route.return_value = RouteInfo(gateway=None)
    res = RoutingMtuCheck().execute(adapter)
    assert res.status == CheckStatus.FAIL
