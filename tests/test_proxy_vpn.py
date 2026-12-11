"""Unit tests for ProxyVpnCheck."""

from unittest.mock import MagicMock

from netdiag.checks.proxy_vpn import ProxyVpnCheck
from netdiag.models import CheckStatus
from netdiag.platform.base import InterfaceInfo


def test_proxy_vpn_clean_passes() -> None:
    adapter = MagicMock()
    adapter.list_interfaces.return_value = (
        [InterfaceInfo(name="Wi-Fi", is_up=True, ipv4=["192.168.1.5"])],
        "",
    )
    res = ProxyVpnCheck().execute(adapter, environ={})
    assert res.status == CheckStatus.PASS
    assert res.metrics["active"] is False


def test_proxy_env_warns() -> None:
    adapter = MagicMock()
    adapter.list_interfaces.return_value = ([], "")
    res = ProxyVpnCheck().execute(adapter, environ={"HTTPS_PROXY": "http://127.0.0.1:8080"})
    assert res.status == CheckStatus.WARN
    assert res.metrics["active"] is True
    assert "HTTPS_PROXY" in res.metrics["proxy_env"]


def test_vpn_interface_warns() -> None:
    adapter = MagicMock()
    adapter.list_interfaces.return_value = (
        [InterfaceInfo(name="wg0", is_up=True, ipv4=["10.0.0.2"])],
        "",
    )
    res = ProxyVpnCheck().execute(adapter, environ={})
    assert res.status == CheckStatus.WARN
    assert res.metrics["vpn_interfaces"] == ["wg0"]
