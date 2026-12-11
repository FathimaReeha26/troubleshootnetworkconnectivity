"""Check registry and exports for netdiag."""

from __future__ import annotations

from netdiag.checks.base import CHECK_ORDER, BaseCheck
from netdiag.checks.dns import DnsCheck
from netdiag.checks.gateway import GatewayCheck
from netdiag.checks.http import HttpCheck
from netdiag.checks.interfaces import InterfacesCheck
from netdiag.checks.ip_reach import IpReachabilityCheck
from netdiag.checks.proxy_vpn import ProxyVpnCheck
from netdiag.checks.routing_mtu import RoutingMtuCheck
from netdiag.checks.traceroute import TracerouteCheck

ALL_CHECKS: dict[str, BaseCheck] = {
    "interfaces": InterfacesCheck(),
    "gateway": GatewayCheck(),
    "ip_reachability": IpReachabilityCheck(),
    "dns": DnsCheck(),
    "routing_mtu": RoutingMtuCheck(),
    "http": HttpCheck(),
    "proxy_vpn": ProxyVpnCheck(),
    "traceroute": TracerouteCheck(),
}

CHECK_ALIASES: dict[str, str] = {
    "iface": "interfaces",
    "interface": "interfaces",
    "gw": "gateway",
    "ip": "ip_reachability",
    "reachability": "ip_reachability",
    "mtu": "routing_mtu",
    "routing": "routing_mtu",
    "https": "http",
    "proxy": "proxy_vpn",
    "vpn": "proxy_vpn",
    "trace": "traceroute",
}


def get_check(name: str) -> BaseCheck:
    """Resolve a check name or alias to its BaseCheck instance."""
    key = CHECK_ALIASES.get(name.lower(), name.lower())
    if key not in ALL_CHECKS:
        valid = ", ".join(CHECK_ORDER)
        raise KeyError(f"Unknown check '{name}'. Valid checks: {valid}")
    return ALL_CHECKS[key]


__all__ = [
    "ALL_CHECKS",
    "CHECK_ALIASES",
    "CHECK_ORDER",
    "BaseCheck",
    "DnsCheck",
    "GatewayCheck",
    "HttpCheck",
    "InterfacesCheck",
    "IpReachabilityCheck",
    "ProxyVpnCheck",
    "RoutingMtuCheck",
    "TracerouteCheck",
    "get_check",
]
