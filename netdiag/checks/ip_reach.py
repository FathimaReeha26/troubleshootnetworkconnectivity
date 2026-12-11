"""Check 3: Direct public IPv4 reachability (1.1.1.1 and 8.8.8.8)."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PingStats, PlatformAdapter

DEFAULT_IP_TARGETS = ("1.1.1.1", "8.8.8.8")


class IpReachabilityCheck(BaseCheck):
    """Ping well-known public IP addresses to test upstream routing without DNS."""

    name = "ip_reachability"
    description = "Ping 1.1.1.1 and 8.8.8.8 to verify internet IP reachability"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        targets = list(kwargs.get("targets") or DEFAULT_IP_TARGETS)
        count = int(kwargs.get("count", 3))
        timeout = float(kwargs.get("timeout", 2.0))

        stats_list: list[PingStats] = [
            adapter.ping(ip, count=count, timeout=timeout) for ip in targets
        ]
        raw = "\n".join(s.raw_output for s in stats_list if s.raw_output).strip()
        needs_root = any(s.needs_root for s in stats_list)

        per_target = {
            s.target: {
                "reachable": s.reachable,
                "latency_ms": s.avg_latency_ms,
                "packet_loss_pct": s.packet_loss_pct,
            }
            for s in stats_list
        }
        reachable_stats = [s for s in stats_list if s.reachable]
        latencies = [s.avg_latency_ms for s in reachable_stats if s.avg_latency_ms is not None]
        avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else None
        avg_loss = round(sum(s.packet_loss_pct for s in stats_list) / len(stats_list), 2)

        metrics = {
            "targets": per_target,
            "reachable_count": len(reachable_stats),
            "avg_latency_ms": avg_latency,
            "packet_loss_pct": avg_loss,
        }

        if needs_root and not reachable_stats:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message="Insufficient permissions to send ICMP pings to public IPs.",
                suggestion="Run with elevated privileges or enable unprivileged ICMP.",
                needs_root=True,
                raw_output=raw,
            )

        if not reachable_stats:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message=f"All public IP targets unreachable ({', '.join(targets)}).",
                suggestion="Check ISP/modem link, upstream routing, or firewall blocking outbound ICMP.",
                raw_output=raw,
            )

        if len(reachable_stats) < len(stats_list) or any(s.packet_loss_pct > 0 for s in reachable_stats):
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=(
                    f"{len(reachable_stats)}/{len(stats_list)} public IPs reachable "
                    f"(avg {avg_latency} ms, {avg_loss:.0f}% loss)."
                ),
                suggestion="Partial upstream packet loss or one public IP is blocked/rate-limited.",
                raw_output=raw,
            )

        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message=f"Public IPs reachable (avg {avg_latency} ms, 0% loss).",
            raw_output=raw,
        )
