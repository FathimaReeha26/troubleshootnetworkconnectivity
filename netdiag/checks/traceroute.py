"""Check 8: Optional traceroute with per-hop latency."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter


class TracerouteCheck(BaseCheck):
    """Trace the route to a target host with per-hop latency."""

    name = "traceroute"
    description = "Trace network path and per-hop latency to a target host"
    optional = True

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        target = str(kwargs.get("host") or kwargs.get("target") or "1.1.1.1")
        max_hops = int(kwargs.get("max_hops", 15))
        timeout = float(kwargs.get("timeout", 2.0))

        available, hops, raw = adapter.traceroute(target, max_hops=max_hops, timeout=timeout)
        if not available:
            return CheckResult(
                name=self.name,
                status=CheckStatus.SKIPPED,
                metrics={"target": target, "hops": []},
                message="Traceroute tool is not installed on this system.",
                suggestion="Install `traceroute` (Linux/macOS) or ensure `tracert` is on PATH (Windows).",
                raw_output=raw,
            )

        metrics = {
            "target": target,
            "hop_count": len(hops),
            "hops": hops,
        }
        if not hops:
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=f"Traceroute to {target} produced no hops.",
                suggestion="ICMP/UDP TTL-exceeded replies may be filtered by a firewall.",
                raw_output=raw,
            )

        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message=f"Traced {len(hops)} hop(s) to {target}.",
            raw_output=raw,
        )
