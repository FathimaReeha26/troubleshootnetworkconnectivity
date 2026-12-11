"""Check 1: Network interfaces up/down state and IP addresses."""

from __future__ import annotations

from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter


class InterfacesCheck(BaseCheck):
    """List interfaces with up/down state and IP addresses."""

    name = "interfaces"
    description = "Verify at least one non-loopback network interface is up with an IP"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        interfaces, raw = adapter.list_interfaces()

        serialized = [
            {
                "name": iface.name,
                "up": iface.is_up,
                "loopback": iface.is_loopback,
                "ipv4": iface.ipv4,
                "ipv6": iface.ipv6,
            }
            for iface in interfaces
        ]

        active_non_loopback = [
            iface
            for iface in interfaces
            if iface.is_up
            and not iface.is_loopback
            and (
                any(not ip.startswith("127.") for ip in iface.ipv4)
                or any(ip != "::1" for ip in iface.ipv6)
            )
        ]

        metrics = {
            "interfaces": serialized,
            "total_count": len(interfaces),
            "active_non_loopback_count": len(active_non_loopback),
            "active_names": [i.name for i in active_non_loopback],
        }

        if not active_non_loopback:
            return CheckResult(
                name=self.name,
                status=CheckStatus.FAIL,
                metrics=metrics,
                message="No non-loopback network interface is up with an IP address.",
                suggestion="Enable Wi-Fi or plug in an Ethernet cable, then verify IP/DHCP assignment.",
                raw_output=raw,
            )

        summary = ", ".join(
            f"{i.name} ({i.ipv4[0] if i.ipv4 else i.ipv6[0]})" for i in active_non_loopback
        )
        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message=f"Active interface(s): {summary}.",
            raw_output=raw,
        )
