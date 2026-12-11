"""Unit tests for HttpCheck with mocked probe_http."""

from unittest.mock import MagicMock, patch

from netdiag.checks.http import HttpCheck
from netdiag.models import CheckStatus
from netdiag.platform.net import HttpProbeResult


def test_http_pass() -> None:
    adapter = MagicMock()
    probe = HttpProbeResult(
        url="https://example.com",
        tcp_connected=True,
        tcp_ms=15.0,
        tls_valid=True,
        tls_expires_in_days=90,
        status_code=200,
        total_ms=45.0,
        raw_output="HTTP/1.1 200 OK",
    )
    with patch("netdiag.checks.http.probe_http", return_value=probe):
        res = HttpCheck().execute(adapter, url="https://example.com")

    assert res.status == CheckStatus.PASS
    assert res.metrics["status_code"] == 200
    assert res.metrics["tls_valid"] is True


def test_http_tls_failure() -> None:
    adapter = MagicMock()
    probe = HttpProbeResult(
        url="https://example.com",
        tcp_connected=True,
        tcp_ms=10.0,
        tls_valid=False,
        tls_error="CERTIFICATE_VERIFY_FAILED",
        total_ms=20.0,
        error="TLS verification failed",
    )
    with patch("netdiag.checks.http.probe_http", return_value=probe):
        res = HttpCheck().execute(adapter, url="https://example.com")

    assert res.status == CheckStatus.FAIL
    assert "TLS certificate verification failed" in res.message


def test_http_expiring_cert_warns() -> None:
    adapter = MagicMock()
    probe = HttpProbeResult(
        url="https://example.com",
        tcp_connected=True,
        tcp_ms=10.0,
        tls_valid=True,
        tls_expires_in_days=5,
        status_code=200,
        total_ms=30.0,
    )
    with patch("netdiag.checks.http.probe_http", return_value=probe):
        res = HttpCheck().execute(adapter, url="https://example.com")

    assert res.status == CheckStatus.WARN


def test_http_tcp_fail() -> None:
    adapter = MagicMock()
    probe = HttpProbeResult(
        url="https://example.com",
        tcp_connected=False,
        total_ms=2000.0,
        error="TCP connection failed: timed out",
    )
    with patch("netdiag.checks.http.probe_http", return_value=probe):
        res = HttpCheck().execute(adapter, url="https://example.com")

    assert res.status == CheckStatus.FAIL
