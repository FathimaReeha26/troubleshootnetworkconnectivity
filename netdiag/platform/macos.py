"""macOS network platform adapter."""

from __future__ import annotations

import re
import shutil
from typing import Any

from netdiag.platform.base import InterfaceInfo, PingStats, PlatformAdapter, RouteInfo
from netdiag.platform.linux import parse_unix_ping, parse_unix_traceroute
from netdiag.platform.net import run_command


class MacOSAdapter(PlatformAdapter):
    """macOS implementation using ifconfig, route, ping, and traceroute."""

    def list_interfaces(self) -> tuple[list[InterfaceInfo], str]:
        res = run_command(["ifconfig"], timeout=5.0)
        interfaces: list[InterfaceInfo] = []
        current: InterfaceInfo | None = None
        for line in res.stdout.splitlines():
            m_hdr = re.match(r"^([a-zA-Z0-9_.-]+):\s+flags=\d+<([^>]*)>", line)
            if m_hdr:
                name = m_hdr.group(1)
                flags = m_hdr.group(2).split(",")
                is_up = "UP" in flags and "RUNNING" in flags
                is_lb = "LOOPBACK" in flags or name.startswith("lo")
                current = InterfaceInfo(name=name, is_up=is_up, is_loopback=is_lb)
                interfaces.append(current)
                continue
            if current is not None:
                m_v4 = re.match(r"^\s+inet\s+(\d+\.\d+\.\d+\.\d+)", line)
                if m_v4:
                    current.ipv4.append(m_v4.group(1))
                m_v6 = re.match(r"^\s+inet6\s+([0-9a-fA-F:]+)", line)
                if m_v6:
                    current.ipv6.append(m_v6.group(1))
        return interfaces, res.combined

    def get_default_gateway(self) -> tuple[str | None, str]:
        route = self.get_default_route()
        return route.gateway, route.raw_output

    def get_default_route(self) -> RouteInfo:
        res = run_command(["route", "-n", "get", "default"], timeout=5.0)
        gw = None
        iface = None
        m_gw = re.search(r"^\s*gateway:\s*(\d+\.\d+\.\d+\.\d+)", res.stdout, re.MULTILINE)
        if m_gw:
            gw = m_gw.group(1)
        m_if = re.search(r"^\s*interface:\s*(\S+)", res.stdout, re.MULTILINE)
        if m_if:
            iface = m_if.group(1)
        return RouteInfo(gateway=gw, interface=iface, raw_output=res.combined)

    def ping(
        self,
        target: str,
        count: int = 3,
        timeout: float = 2.0,
        packet_size: int | None = None,
        dont_fragment: bool = False,
    ) -> PingStats:
        wait_ms = max(500, int(timeout * 1000))
        args = ["ping", "-c", str(count), "-W", str(wait_ms)]
        if dont_fragment:
            args.append("-D")
        if packet_size is not None:
            args.extend(["-s", str(packet_size)])
        args.append(target)
        res = run_command(args, timeout=max(5.0, count * timeout + 3.0))
        return parse_unix_ping(target, res.combined, res.returncode)

    def traceroute(
        self,
        target: str,
        max_hops: int = 20,
        timeout: float = 2.0,
    ) -> tuple[bool, list[dict[str, Any]], str]:
        exe = shutil.which("traceroute")
        if not exe:
            return False, [], "traceroute not installed"
        args = [exe, "-n", "-m", str(max_hops), "-w", str(max(1, int(timeout))), target]
        res = run_command(args, timeout=max(15.0, max_hops * timeout + 5.0))
        return True, parse_unix_traceroute(res.combined), res.combined
