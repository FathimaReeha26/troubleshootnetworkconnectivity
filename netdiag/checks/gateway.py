"""Check 2: Default gateway detection and ICMP reachability."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter


class GatewayCheck(BaseCheck):
    """Detect the default gateway, ping it, and report latency and packet loss."""

    name = "gateway"
    description = "Detect default gateway and measure latency/packet loss"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        timeout = float(kwargs.get("timeout", 2.0))
        count = int(kwargs.get("count", 3))
        gateway, gw_raw = adapter.get_default_gateway()
        if not gateway:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics={"gateway": None, "latency_ms": None, "packet_loss_pct": 100.0},
                message="No default gateway detected.",
                suggestion="Verify your network adapter has an active DHCP lease or configure a default gateway.",
                raw_output=gw_raw,
            )

        stats = adapter.ping(gateway, count=count, timeout=timeout)
        raw = f"{gw_raw}\n{stats.raw_output}".strip()
        metrics = {
            "gateway": gateway,
            "latency_ms": stats.avg_latency_ms,
            "min_latency_ms": stats.min_latency_ms,
            "max_latency_ms": stats.max_latency_ms,
            "packet_loss_pct": stats.packet_loss_pct,
        }

        if stats.needs_root:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message=f"Insufficient permissions to ping gateway {gateway}.",
                suggestion="Run with elevated privileges or grant ICMP ping capabilities.",
                needs_root=True,
                raw_output=raw,
            )

        if not stats.reachable:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message=f"Default gateway {gateway} is unreachable (100% packet loss).",
                suggestion="Check Wi-Fi/Ethernet link, verify router power, or renew your DHCP lease.",
                raw_output=raw,
            )

        if stats.packet_loss_pct > 0:
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=(
                    f"Gateway {gateway} reachable with {stats.packet_loss_pct:.0f}% packet loss "
                    f"(avg {stats.avg_latency_ms} ms)."
                ),
                suggestion="Intermittent local link loss detected; check Wi-Fi signal or Ethernet cabling.",
                raw_output=raw,
            )

        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message=f"Gateway {gateway} reachable (avg {stats.avg_latency_ms} ms, 0% loss).",
            raw_output=raw,
        )
