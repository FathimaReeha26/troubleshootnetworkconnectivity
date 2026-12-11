"""Check 6: HTTP/HTTPS TCP connection, TLS certificate validity, and GET timing."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter
from netdiag.platform.net import HttpProbeResult, probe_http

DEFAULT_HTTP_TARGETS = ("https://example.com", "https://cloudflare.com")


class HttpCheck(BaseCheck):
    """Test TCP connection, TLS certificate validity, and HTTP GET response."""

    name = "http"
    description = "Verify TCP, TLS certificate validity, and HTTP GET response"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        url = kwargs.get("url")
        if url:
            targets = [str(url)]
        else:
            targets = list(kwargs.get("targets") or DEFAULT_HTTP_TARGETS)
        timeout = float(kwargs.get("timeout", 5.0))

        results: list[HttpProbeResult] = [probe_http(t, timeout=timeout) for t in targets]
        raw_parts = [f"=== {r.url} ===\n{r.raw_output or r.error or ''}" for r in results]
        raw_output = "\n".join(raw_parts).strip()

        target_metrics: dict[str, dict[str, Any]] = {}
        ok_count = 0
        tls_failures: list[str] = []
        expiring_soon: list[str] = []
        server_errors: list[str] = []

        for r in results:
            target_metrics[r.url] = {
                "tcp_connected": r.tcp_connected,
                "tcp_ms": round(r.tcp_ms, 2) if r.tcp_ms is not None else None,
                "tls_valid": r.tls_valid,
                "tls_expires_in_days": r.tls_expires_in_days,
                "status_code": r.status_code,
                "total_ms": round(r.total_ms, 2),
                "error": r.error,
            }
            if r.tls_valid is False:
                tls_failures.append(r.url)
            if r.tls_expires_in_days is not None and r.tls_expires_in_days < 14:
                expiring_soon.append(f"{r.url} ({r.tls_expires_in_days}d)")
            if r.status_code is not None:
                if r.status_code >= 500:
                    server_errors.append(f"{r.url} ({r.status_code})")
                elif r.tls_valid is not False:
                    ok_count += 1

        avg_ms = round(sum(r.total_ms for r in results) / len(results), 2) if results else None
        primary = results[0] if results else None
        metrics = {
            "targets": target_metrics,
            "avg_ms": avg_ms,
            "status_code": primary.status_code if primary else None,
            "tls_valid": primary.tls_valid if primary else None,
        }

        if tls_failures and ok_count == 0:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message=f"TLS certificate verification failed for {', '.join(tls_failures)}.",
                suggestion="Check your system clock/date, proxy/MITM certificates, or captive portal.",
                raw_output=raw_output,
            )

        if ok_count == 0:
            first_err = next((r.error for r in results if r.error), "HTTP request failed")
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message=f"All HTTP/HTTPS probes failed ({first_err}).",
                suggestion="Check firewall rules for ports 80/443, proxy settings, or upstream connectivity.",
                raw_output=raw_output,
            )

        if ok_count < len(results) or tls_failures or expiring_soon or server_errors:
            notes: list[str] = []
            if tls_failures:
                notes.append(f"TLS failed: {', '.join(tls_failures)}")
            if expiring_soon:
                notes.append(f"TLS expiring soon: {', '.join(expiring_soon)}")
            if server_errors:
                notes.append(f"5xx responses: {', '.join(server_errors)}")
            if ok_count < len(results) and not notes:
                notes.append(f"{ok_count}/{len(results)} targets succeeded")
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=f"HTTP/HTTPS partially degraded ({'; '.join(notes)}).",
                suggestion="Inspect failing target(s) or proxy/TLS interception settings.",
                raw_output=raw_output,
            )

        codes = ", ".join(str(r.status_code) for r in results)
        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message=f"HTTP/HTTPS OK (status {codes}, avg {avg_ms} ms, TLS valid).",
            raw_output=raw_output,
        )
