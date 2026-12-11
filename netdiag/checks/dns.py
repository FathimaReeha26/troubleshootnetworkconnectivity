"""Check 4: DNS resolution via system resolver and public resolver (1.1.1.1)."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter
from netdiag.platform.net import resolve_system_dns, resolve_udp_dns

DEFAULT_DOMAINS = ("example.com", "cloudflare.com", "google.com")


class DnsCheck(BaseCheck):
    """Compare system DNS resolver against public resolver 1.1.1.1."""

    name = "dns"
    description = "Resolve domains using system and public (1.1.1.1) DNS resolvers"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        domains = list(kwargs.get("domains") or DEFAULT_DOMAINS)
        timeout = float(kwargs.get("timeout", 3.0))
        public_ns = str(kwargs.get("nameserver", "1.1.1.1"))

        per_domain: dict[str, dict[str, Any]] = {}
        sys_times: list[float] = []
        pub_times: list[float] = []
        sys_successes = 0
        pub_successes = 0

        for domain in domains:
            sys_ips, sys_ms, sys_err = resolve_system_dns(domain, timeout=timeout)
            pub_ips, pub_ms, pub_err = resolve_udp_dns(domain, nameserver=public_ns, timeout=timeout)

            if sys_ips:
                sys_successes += 1
                sys_times.append(sys_ms)
            if pub_ips:
                pub_successes += 1
                pub_times.append(pub_ms)

            per_domain[domain] = {
                "system": {"ips": sys_ips, "latency_ms": round(sys_ms, 2), "error": sys_err},
                "public": {"ips": pub_ips, "latency_ms": round(pub_ms, 2), "error": pub_err},
            }

        system_ok = sys_successes > 0
        public_ok = pub_successes > 0
        sys_avg = round(sum(sys_times) / len(sys_times), 2) if sys_times else None
        pub_avg = round(sum(pub_times) / len(pub_times), 2) if pub_times else None

        metrics = {
            "domains": per_domain,
            "system_ok": system_ok,
            "public_ok": public_ok,
            "system_avg_ms": sys_avg,
            "public_avg_ms": pub_avg,
            "public_nameserver": public_ns,
        }

        if system_ok and public_ok:
            return CheckResult(
                name=self.name,
                status=CheckStatus.PASS,
                metrics=metrics,
                message=f"DNS OK (system avg {sys_avg} ms, {public_ns} avg {pub_avg} ms).",
            )
        if public_ok and not system_ok:
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=f"System DNS failed, but public resolver {public_ns} succeeded ({pub_avg} ms).",
                suggestion=f"Your configured system DNS server is not responding; switch DNS to {public_ns} or 8.8.8.8.",
            )
        if system_ok and not public_ok:
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=f"System DNS succeeded ({sys_avg} ms), but public resolver {public_ns} failed.",
                suggestion="Outbound UDP/53 to public resolvers may be blocked by a firewall or captive portal.",
            )

        return CheckResult(
            name=self.name,
            status=CheckStatus.FAIL,
            metrics=metrics,
            message=f"Both system DNS and public resolver {public_ns} failed.",
            suggestion="Check DNS server configuration, UDP port 53 access, or captive portal login.",
        )
