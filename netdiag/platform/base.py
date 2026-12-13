"""Common platform interface and OS dispatch for netdiag."""

from __future__ import annotations

import os
import platform
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class InterfaceInfo:
    """Normalized network interface representation across OSes."""

    name: str
    is_up: bool
    ipv4: list[str] = field(default_factory=list)
    ipv6: list[str] = field(default_factory=list)
    is_loopback: bool = False


@dataclass
class PingStats:
    """Normalized ICMP ping statistics."""

    target: str
    reachable: bool
    transmitted: int = 0
    received: int = 0
    packet_loss_pct: float = 100.0
    avg_latency_ms: float | None = None
    min_latency_ms: float | None = None
    max_latency_ms: float | None = None
    raw_output: str = ""
    needs_root: bool = False


@dataclass
class RouteInfo:
    """Normalized default route details."""

    gateway: str | None
    interface: str | None = None
    destination: str = "default"
    raw_output: str = ""


class PlatformAdapter(ABC):
    """Abstract interface for OS-specific network inspection."""

    @abstractmethod
    def list_interfaces(self) -> tuple[list[InterfaceInfo], str]:
        """Return all network interfaces and raw command output."""

    @abstractmethod
    def get_default_gateway(self) -> tuple[str | None, str]:
        """Return the default gateway IPv4 address (or None) and raw output."""

    @abstractmethod
    def get_default_route(self) -> RouteInfo:
        """Return default route details."""

    @abstractmethod
    def ping(
        self,
        target: str,
        count: int = 3,
        timeout: float = 2.0,
        packet_size: int | None = None,
        dont_fragment: bool = False,
    ) -> PingStats:
        """Run an ICMP ping against target with strict timeout."""

    @abstractmethod
    def traceroute(
        self,
        target: str,
        max_hops: int = 20,
        timeout: float = 2.0,
    ) -> tuple[bool, list[dict[str, Any]], str]:
        """Run traceroute. Returns (tool_installed, hops, raw_output)."""


VPN_INTERFACE_KEYWORDS = (
    "tun",
    "tap",
    "wg",
    "wireguard",
    "utun",
    "ppp",
    "tailscale",
    "nordlynx",
    "proton",
    "openvpn",
    "anyconnect",
    "zerotier",
    "hamachi",
    "vpn",
)


def is_vpn_interface_name(name: str) -> bool:
    """Heuristic check for VPN/tunnel interface names."""
    lower = name.lower()
    return any(kw in lower for kw in VPN_INTERFACE_KEYWORDS)


def is_android() -> bool:
    """Return True when running inside Android / Termux."""
    if os.environ.get("ANDROID_ROOT") or os.environ.get("TERMUX_VERSION"):
        return True
    return "android" in platform.platform().lower()


def get_platform_adapter() -> PlatformAdapter:
    """Return the PlatformAdapter for the current operating system."""
    system = platform.system().lower()
    if system == "windows":
        from netdiag.platform.windows import WindowsAdapter

        return WindowsAdapter()
    if system == "darwin":
        from netdiag.platform.macos import MacOSAdapter

        return MacOSAdapter()
    if system == "linux" and is_android():
        from netdiag.platform.android import AndroidAdapter

        return AndroidAdapter()
    from netdiag.platform.linux import LinuxAdapter

    return LinuxAdapter()
