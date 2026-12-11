"""Check 5: Default route inspection and Path MTU (DF ping) check."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter


class RoutingMtuCheck(BaseCheck):
    """Inspect default route and test Don't-Fragment pings for MTU issues."""

    name = "routing_mtu"
    description = "Verify default route and test path MTU with DF pings"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        target = str(kwargs.get("target", "1.1.1.1"))
        timeout = float(kwargs.get("timeout", 2.0))
        small_size = int(kwargs.get("small_size", 64))
        large_size = int(kwargs.get("large_size", 1472))

        route = adapter.get_default_route()
        if not route.gateway:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics={"gateway": None, "interface": route.interface},
                message="No default route found.",
                suggestion="Verify DHCP or static route configuration.",
                raw_output=route.raw_output,
            )

        small = adapter.ping(
            target, count=2, timeout=timeout, packet_size=small_size, dont_fragment=True
        )
        large = adapter.ping(
            target, count=2, timeout=timeout, packet_size=large_size, dont_fragment=True
        )
        raw = "\n".join(p for p in (route.raw_output, small.raw_output, large.raw_output) if p).strip()
        needs_root = small.needs_root or large.needs_root

        metrics = {
            "gateway": route.gateway,
            "interface": route.interface,
            "target": target,
            "small_df_ok": small.reachable,
            "large_df_ok": large.reachable,
            "large_payload_bytes": large_size,
        }

        if needs_root and not small.reachable:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message="Insufficient permissions for DF ping check.",
                suggestion="Run with elevated privileges to test Path MTU.",
                needs_root=True,
                raw_output=raw,
            )

        if small.reachable and not large.reachable:
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=(
                    f"Route via {route.gateway} ({route.interface or 'default'}) OK, "
                    f"but {large_size}-byte DF ping failed while {small_size}-byte succeeded."
                ),
                suggestion="Possible MTU/fragmentation issue; try lowering MTU (e.g., 1400 or 1280 for VPN/PPPoE).",
                raw_output=raw,
            )

        if not small.reachable:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message=f"Default route via {route.gateway} present, but DF pings to {target} failed.",
                suggestion="Check upstream routing or firewall rules blocking ICMP.",
                raw_output=raw,
            )

        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message=f"Default route via {route.gateway} ({route.interface or 'default'}), MTU {large_size + 28} OK.",
            raw_output=raw,
        )
