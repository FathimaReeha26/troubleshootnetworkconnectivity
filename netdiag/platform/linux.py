"""Linux network platform adapter."""

from __future__ import annotations

import json
import re
import shutil
from typing import Any

from netdiag.platform.base import InterfaceInfo, PingStats, PlatformAdapter, RouteInfo
from netdiag.platform.net import run_command


def parse_unix_ping(target: str, output: str, returncode: int) -> PingStats:
    """Parse Linux/macOS `ping` output into PingStats."""
    tx = rx = 0
    loss = 100.0
    m_pkt = re.search(
        r"(\d+)\s+packets transmitted,\s+(\d+)\s+(?:packets\s+)?received.*?(\d+(?:\.\d+)?)%\s+packet loss",
        output,
        re.IGNORECASE,
    )
    if m_pkt:
        tx = int(m_pkt.group(1))
        rx = int(m_pkt.group(2))
        loss = float(m_pkt.group(3))

    min_ms = avg_ms = max_ms = None
    m_rtt = re.search(
        r"(?:rtt|round-trip)\s+min/avg/max/(?:mdev|stddev)\s*=\s*([\d.]+)/([\d.]+)/([\d.]+)/[\d.]+\s*ms",
        output,
        re.IGNORECASE,
    )
    if m_rtt:
        min_ms = float(m_rtt.group(1))
        avg_ms = float(m_rtt.group(2))
        max_ms = float(m_rtt.group(3))

    needs_root = "operation not permitted" in output.lower() or "permission denied" in output.lower()
    reachable = rx > 0 and (returncode == 0 or loss < 100.0)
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
        needs_root=needs_root,
    )


def parse_unix_traceroute(output: str) -> list[dict[str, Any]]:
    """Parse Linux/macOS `traceroute -n` output into hop dicts."""
    hops: list[dict[str, Any]] = []
    for line in output.splitlines():
        m = re.match(r"^\s*(\d+)\s+(.+)$", line)
        if not m:
            continue
        hop_num = int(m.group(1))
        rest = m.group(2).strip()
        if rest.startswith("*"):
            hops.append({"hop": hop_num, "host": "*", "latency_ms": None})
            continue
        tokens = rest.split()
        host = tokens[0] if tokens else "*"
        rtts = [float(x) for x in re.findall(r"([\d.]+)\s*ms", rest)]
        avg_rtt = round(sum(rtts) / len(rtts), 2) if rtts else None
        hops.append({"hop": hop_num, "host": host, "latency_ms": avg_rtt})
    return hops


class LinuxAdapter(PlatformAdapter):
    """Linux implementation using ip, ping, and traceroute."""

    def list_interfaces(self) -> tuple[list[InterfaceInfo], str]:
        res = run_command(["ip", "-j", "addr", "show"], timeout=5.0)
        interfaces: list[InterfaceInfo] = []
        if res.returncode == 0 and res.stdout.strip():
            try:
                data = json.loads(res.stdout)
                for item in data:
                    name = item.get("ifname", "")
                    flags = item.get("flags", [])
                    operstate = str(item.get("operstate", "")).upper()
                    is_loopback = "LOOPBACK" in flags or name == "lo"
                    is_up = operstate == "UP" or ("UP" in flags and is_loopback)
                    ipv4: list[str] = []
                    ipv6: list[str] = []
                    for addr in item.get("addr_info", []):
                        local = addr.get("local")
                        if not local:
                            continue
                        if addr.get("family") == "inet":
                            ipv4.append(local)
                        elif addr.get("family") == "inet6":
                            ipv6.append(local)
                    interfaces.append(
                        InterfaceInfo(
                            name=name,
                            is_up=is_up,
                            ipv4=ipv4,
                            ipv6=ipv6,
                            is_loopback=is_loopback,
                        )
                    )
                return interfaces, res.combined
            except json.JSONDecodeError:
                pass
        return interfaces, res.combined

    def get_default_gateway(self) -> tuple[str | None, str]:
        route = self.get_default_route()
        return route.gateway, route.raw_output

    def get_default_route(self) -> RouteInfo:
        res = run_command(["ip", "route", "show", "default"], timeout=5.0)
        gw = None
        iface = None
        m_gw = re.search(r"\bvia\s+(\d+\.\d+\.\d+\.\d+)", res.stdout)
        if m_gw:
            gw = m_gw.group(1)
        m_dev = re.search(r"\bdev\s+(\S+)", res.stdout)
        if m_dev:
            iface = m_dev.group(1)
        return RouteInfo(gateway=gw, interface=iface, raw_output=res.combined)

    def ping(
        self,
        target: str,
        count: int = 3,
        timeout: float = 2.0,
        packet_size: int | None = None,
        dont_fragment: bool = False,
    ) -> PingStats:
        wait_sec = max(1, int(timeout))
        args = ["ping", "-c", str(count), "-W", str(wait_sec)]
        if dont_fragment:
            args.extend(["-M", "do"])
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
