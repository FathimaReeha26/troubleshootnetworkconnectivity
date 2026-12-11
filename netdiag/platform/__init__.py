"""OS-specific network inspection adapters."""

from netdiag.platform.base import (
    InterfaceInfo,
    PingStats,
    PlatformAdapter,
    RouteInfo,
    get_platform_adapter,
    is_vpn_interface_name,
)

__all__ = [
    "InterfaceInfo",
    "PingStats",
    "PlatformAdapter",
    "RouteInfo",
    "get_platform_adapter",
    "is_vpn_interface_name",
]
