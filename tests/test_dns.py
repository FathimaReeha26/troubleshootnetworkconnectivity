"""Unit tests for DnsCheck with mocked DNS lookups."""

from unittest.mock import MagicMock, patch

from netdiag.checks.dns import DnsCheck
from netdiag.models import CheckStatus


def test_dns_both_pass() -> None:
    adapter = MagicMock()
    with (
        patch("netdiag.checks.dns.resolve_system_dns", return_value=(["93.184.216.34"], 12.0, None)),
        patch("netdiag.checks.dns.resolve_udp_dns", return_value=(["93.184.216.34"], 8.0, None)),
    ):
        res = DnsCheck().execute(adapter, domains=["example.com"])

    assert res.status == CheckStatus.PASS
    assert res.metrics["system_ok"] is True
    assert res.metrics["public_ok"] is True
    assert res.metrics["system_avg_ms"] == 12.0
    assert res.metrics["public_avg_ms"] == 8.0


def test_dns_only_public_warns() -> None:
    adapter = MagicMock()
    with (
        patch("netdiag.checks.dns.resolve_system_dns", return_value=([], 100.0, "timed out")),
        patch("netdiag.checks.dns.resolve_udp_dns", return_value=(["93.184.216.34"], 10.0, None)),
    ):
        res = DnsCheck().execute(adapter, domains=["example.com"])

    assert res.status == CheckStatus.WARN
    assert "system dns failed" in res.message.lower()
    assert res.suggestion


def test_dns_only_system_warns() -> None:
    adapter = MagicMock()
    with (
        patch("netdiag.checks.dns.resolve_system_dns", return_value=(["93.184.216.34"], 10.0, None)),
        patch("netdiag.checks.dns.resolve_udp_dns", return_value=([], 100.0, "timed out")),
    ):
        res = DnsCheck().execute(adapter, domains=["example.com"])

    assert res.status == CheckStatus.WARN
    assert "public resolver" in res.message.lower()


def test_dns_both_fail() -> None:
    adapter = MagicMock()
    with (
        patch("netdiag.checks.dns.resolve_system_dns", return_value=([], 100.0, "fail")),
        patch("netdiag.checks.dns.resolve_udp_dns", return_value=([], 100.0, "fail")),
    ):
        res = DnsCheck().execute(adapter, domains=["example.com"])

    assert res.status == CheckStatus.FAIL
