"""Android (Termux) network platform adapter."""

from __future__ import annotations

import re
import shutil

from netdiag.platform.base import InterfaceInfo, PingStats, RouteInfo
from netdiag.platform.linux import LinuxAdapter, parse_unix_ping
from netdiag.platform.net import run_command


def parse_android_ifconfig(output: str) -> list[InterfaceInfo]:
    """Parse Toybox/Termux `ifconfig` output into InterfaceInfo objects."""
    interfaces: list[InterfaceInfo] = []
    current: InterfaceInfo | None = None

    for line in output.splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            if current is not None:
                interfaces.append(current)
            name = line.split(":", 1)[0].split()[0]
            upper_line = line.upper()
            is_loopback = name == "lo" or "LOOPBACK" in upper_line
            is_up = "UP" in upper_line
            current = InterfaceInfo(name=name, is_up=is_up, is_loopback=is_loopback)
            continue

        if current is None:
            continue
        stripped = line.strip()
        if "UP" in stripped.split():
            current.is_up = True
        if "LOOPBACK" in stripped.upper():
            current.is_loopback = True

        m_v4 = re.search(r"\binet\s+(?:addr:)?(\d+\.\d+\.\d+\.\d+)", stripped)
        if m_v4:
            current.ipv4.append(m_v4.group(1))
        m_v6 = re.search(r"\binet6\s+(?:addr:\s*)?([0-9a-fA-F:]+)", stripped)
        if m_v6:
            current.ipv6.append(m_v6.group(1))

    if current is not None:
        interfaces.append(current)
    return interfaces


class AndroidAdapter(LinuxAdapter):
    """Android/Termux implementation extending LinuxAdapter with Android fallbacks."""

    def list_interfaces(self) -> tuple[list[InterfaceInfo], str]:
        interfaces, raw = super().list_interfaces()
        if interfaces:
            return interfaces, raw

        res = run_command(["ifconfig"], timeout=5.0)
        if res.returncode == 0 and res.stdout.strip():
            parsed = parse_android_ifconfig(res.stdout)
            if parsed:
                return parsed, res.combined
        return interfaces, raw or res.combined

    def get_default_route(self) -> RouteInfo:
        route = super().get_default_route()
        if route.gateway:
            return route

        res = run_command(["ip", "route", "get", "1.1.1.1"], timeout=5.0)
        m_gw = re.search(r"\bvia\s+(\d+\.\d+\.\d+\.\d+)", res.stdout)
        m_dev = re.search(r"\bdev\s+(\S+)", res.stdout)
        gw = m_gw.group(1) if m_gw else None
        iface = m_dev.group(1) if m_dev else route.interface
        combined = f"{route.raw_output}\n{res.combined}".strip()
        return RouteInfo(gateway=gw, interface=iface, raw_output=combined)

    def ping(
        self,
        target: str,
        count: int = 3,
        timeout: float = 2.0,
        packet_size: int | None = None,
        dont_fragment: bool = False,
    ) -> PingStats:
        ping_bin = shutil.which("ping") or "/system/bin/ping"
        wait_sec = max(1, int(timeout))
        args = [ping_bin, "-c", str(count), "-W", str(wait_sec)]
        if dont_fragment:
            args.extend(["-M", "do"])
        if packet_size is not None:
            args.extend(["-s", str(packet_size)])
        args.append(target)
        res = run_command(args, timeout=max(5.0, count * timeout + 3.0))
        return parse_unix_ping(target, res.combined, res.returncode)
