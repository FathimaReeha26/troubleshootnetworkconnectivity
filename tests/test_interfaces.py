"""Unit tests for InterfacesCheck."""

from unittest.mock import MagicMock

from netdiag.checks.interfaces import InterfacesCheck
from netdiag.models import CheckStatus
from netdiag.platform.base import InterfaceInfo


def test_interfaces_pass() -> None:
    adapter = MagicMock()
    adapter.list_interfaces.return_value = (
        [
            InterfaceInfo(name="lo", is_up=True, ipv4=["127.0.0.1"], is_loopback=True),
            InterfaceInfo(name="Wi-Fi", is_up=True, ipv4=["192.168.1.42"], is_loopback=False),
        ],
        "raw",
    )
    res = InterfacesCheck().execute(adapter)
    assert res.status == CheckStatus.PASS
    assert res.metrics["active_non_loopback_count"] == 1
    assert "Wi-Fi" in res.message


def test_interfaces_fail_only_loopback() -> None:
    adapter = MagicMock()
    adapter.list_interfaces.return_value = (
        [
            InterfaceInfo(name="lo", is_up=True, ipv4=["127.0.0.1"], is_loopback=True),
            InterfaceInfo(name="Ethernet", is_up=False, ipv4=[], is_loopback=False),
        ],
        "raw",
    )
    res = InterfacesCheck().execute(adapter)
    assert res.status == CheckStatus.FAIL
    assert res.metrics["active_non_loopback_count"] == 0
    assert res.suggestion
