"""Windows network platform adapter."""

from __future__ import annotations

import re
import shutil
from typing import Any

from netdiag.platform.base import InterfaceInfo, PingStats, PlatformAdapter, RouteInfo
from netdiag.platform.net import run_command


def parse_windows_ping(target: str, output: str, returncode: int) -> PingStats:
    """Parse Windows `ping` command output into PingStats."""
    tx = rx = 0
    loss = 100.0
    m_pkt = re.search(
        r"Sent\s*=\s*(\d+),\s*Received\s*=\s*(\d+),\s*Lost\s*=\s*(\d+)\s*\((\d+)%\s*loss\)",
        output,
        re.IGNORECASE,
    )
    if m_pkt:
        tx = int(m_pkt.group(1))
        rx = int(m_pkt.group(2))
        loss = float(m_pkt.group(4))

    min_ms = max_ms = avg_ms = None
    m_rtt = re.search(
        r"Minimum\s*=\s*(\d+)ms,\s*Maximum\s*=\s*(\d+)ms,\s*Average\s*=\s*(\d+)ms",
        output,
        re.IGNORECASE,
    )
    if m_rtt:
        min_ms = float(m_rtt.group(1))
        max_ms = float(m_rtt.group(2))
        avg_ms = float(m_rtt.group(3))

    reachable = rx > 0 and returncode == 0 or (rx > 0 and loss < 100.0)
    return PingStats(
        target=target,
        reachable=reachable,
        transmitted=tx,
        received=rx,
        packet_loss_pct=loss,
        avg_latency_ms=avg_ms,
        min_latency_ms=min_ms,
        max_latency_ms=max_ms,
        raw_output=output,
    )


def parse_windows_traceroute(output: str) -> list[dict[str, Any]]:
    """Parse Windows `tracert -d` output into structured hop dicts."""
    hops: list[dict[str, Any]] = []
    for line in output.splitlines():
        m = re.match(r"^\s*(\d+)\s+(.+)$", line)
        if not m:
            continue
        hop_num = int(m.group(1))
        rest = m.group(2).strip()
        if "Request timed out" in rest:
            hops.append({"hop": hop_num, "host": "*", "latency_ms": None})
            continue
        ip_match = re.search(r"(\d+\.\d+\.\d+\.\d+)\s*$", rest)
        host = ip_match.group(1) if ip_match else rest.split()[-1]
        rtts = [float(x) for x in re.findall(r"(\d+)\s*ms", rest)]
        avg_rtt = round(sum(rtts) / len(rtts), 2) if rtts else None
        hops.append({"hop": hop_num, "host": host, "latency_ms": avg_rtt})
    return hops


class WindowsAdapter(PlatformAdapter):
    """Windows implementation using netsh, route, ping, and tracert."""

    def list_interfaces(self) -> tuple[list[InterfaceInfo], str]:
        state_res = run_command(["netsh", "interface", "show", "interface"], timeout=5.0)
        addr_res = run_command(["netsh", "interface", "ipv4", "show", "addresses"], timeout=5.0)
        raw = f"{state_res.combined}\n{addr_res.combined}".strip()

        up_map: dict[str, bool] = {}
        for line in state_res.stdout.splitlines():
            m = re.match(r"^\s*(Enabled|Disabled)\s+(Connected|Disconnected)\s+\S+\s+(.+?)\s*$", line, re.IGNORECASE)
            if m:
                up_map[m.group(3).strip()] = m.group(2).lower() == "connected"

        interfaces: dict[str, InterfaceInfo] = {}
        for name, is_up in up_map.items():
            interfaces[name] = InterfaceInfo(
                name=name,
                is_up=is_up,
                is_loopback="loopback" in name.lower(),
            )

        current_name: str | None = None
        for line in addr_res.stdout.splitlines():
            m_iface = re.match(r'^Configuration for interface "(.+)"', line.strip(), re.IGNORECASE)
            if m_iface:
                current_name = m_iface.group(1).strip()
                if current_name not in interfaces:
                    is_lb = "loopback" in current_name.lower()
                    interfaces[current_name] = InterfaceInfo(
                        name=current_name,
                        is_up=up_map.get(current_name, is_lb),
                        is_loopback=is_lb,
                    )
                continue
            if current_name:
                m_ip = re.match(r"^\s*IP Address:\s*(\d+\.\d+\.\d+\.\d+)", line, re.IGNORECASE)
                if m_ip:
                    ip = m_ip.group(1)
                    if ip.startswith("127."):
                        interfaces[current_name].is_loopback = True
                    interfaces[current_name].ipv4.append(ip)

        return list(interfaces.values()), raw

    def get_default_gateway(self) -> tuple[str | None, str]:
        route = self.get_default_route()
        return route.gateway, route.raw_output

    def get_default_route(self) -> RouteInfo:
        res = run_command(["route", "print", "0.0.0.0"], timeout=5.0)
        best_metric = float("inf")
        best_gw: str | None = None
        best_iface: str | None = None
        for line in res.stdout.splitlines():
            m = re.match(
                r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+\.\d+\.\d+\.\d+)\s+(\d+)\s*$",
                line,
            )
            if m:
                gw, iface_ip, metric = m.group(1), m.group(2), int(m.group(3))
                if metric < best_metric:
                    best_metric = metric
                    best_gw = gw
                    best_iface = iface_ip
        return RouteInfo(gateway=best_gw, interface=best_iface, raw_output=res.combined)

    def ping(
        self,
        target: str,
        count: int = 3,
        timeout: float = 2.0,
        packet_size: int | None = None,
        dont_fragment: bool = False,
    ) -> PingStats:
        timeout_ms = max(500, int(timeout * 1000))
        args = ["ping", "-n", str(count), "-w", str(timeout_ms)]
        if dont_fragment:
            args.append("-f")
        if packet_size is not None:
            args.extend(["-l", str(packet_size)])
        args.append(target)

        total_timeout = max(5.0, count * timeout + 3.0)
        res = run_command(args, timeout=total_timeout)
        return parse_windows_ping(target, res.combined, res.returncode)

    def traceroute(
        self,
        target: str,
        max_hops: int = 20,
        timeout: float = 2.0,
    ) -> tuple[bool, list[dict[str, Any]], str]:
        exe = shutil.which("tracert")
        if not exe:
            return False, [], "tracert not found"
        timeout_ms = max(500, int(timeout * 1000))
        args = [exe, "-d", "-h", str(max_hops), "-w", str(timeout_ms), target]
        res = run_command(args, timeout=max(15.0, max_hops * timeout + 5.0))
        hops = parse_windows_traceroute(res.combined)
        return True, hops, res.combined
