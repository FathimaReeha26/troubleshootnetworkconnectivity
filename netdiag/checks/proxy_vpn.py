"""Check 7: Proxy environment variables and active VPN/tunnel interfaces."""

from __future__ import annotations

import os
from typing import Any

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter, is_vpn_interface_name

PROXY_ENV_KEYS = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)


class ProxyVpnCheck(BaseCheck):
    """Detect proxy environment variables and active VPN or tunnel interfaces."""

    name = "proxy_vpn"
    description = "Detect proxy environment variables and active VPN/tunnel interfaces"

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        env = kwargs.get("environ", os.environ)
        proxy_vars = {k: env[k] for k in PROXY_ENV_KEYS if env.get(k)}

        interfaces, raw = adapter.list_interfaces()
        vpn_ifaces = [
            iface.name for iface in interfaces if iface.is_up and is_vpn_interface_name(iface.name)
        ]

        active = bool(proxy_vars or vpn_ifaces)
        metrics = {
            "proxy_env": proxy_vars,
            "vpn_interfaces": vpn_ifaces,
            "active": active,
        }

        if active:
            parts: list[str] = []
            if proxy_vars:
                parts.append(f"proxy env ({', '.join(sorted(proxy_vars))})")
            if vpn_ifaces:
                parts.append(f"VPN/tunnel interface(s) ({', '.join(vpn_ifaces)})")
            return CheckResult(
                name=self.name,
                status=CheckStatus.WARN,
                metrics=metrics,
                message=f"Detected {' and '.join(parts)} which may alter routing or TLS.",
                suggestion="If connectivity or TLS fails, try temporarily disabling the proxy or disconnecting the VPN.",
                raw_output=raw,
            )

        return CheckResult(
            name=self.name,
            status=CheckStatus.PASS,
            metrics=metrics,
            message="No proxy environment variables or active VPN/tunnel interfaces detected.",
            raw_output=raw,
        )
