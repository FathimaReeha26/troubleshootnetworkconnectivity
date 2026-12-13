"""Unit tests for OS-specific output parsers."""

from unittest.mock import patch

from netdiag.platform.android import AndroidAdapter, parse_android_ifconfig
from netdiag.platform.base import get_platform_adapter
from netdiag.platform.linux import parse_unix_ping, parse_unix_traceroute
from netdiag.platform.net import CommandResult
from netdiag.platform.windows import parse_windows_ping, parse_windows_traceroute


def test_parse_windows_ping_success() -> None:
    sample = """
Pinging 1.1.1.1 with 32 bytes of data:
Reply from 1.1.1.1: bytes=32 time=12ms TTL=57
Reply from 1.1.1.1: bytes=32 time=14ms TTL=57

Ping statistics for 1.1.1.1:
    Packets: Sent = 2, Received = 2, Lost = 0 (0% loss),
Approximate round trip times in milli-seconds:
    Minimum = 12ms, Maximum = 14ms, Average = 13ms
"""
    stats = parse_windows_ping("1.1.1.1", sample, 0)
    assert stats.reachable is True
    assert stats.transmitted == 2
    assert stats.received == 2
    assert stats.packet_loss_pct == 0.0
    assert stats.avg_latency_ms == 13.0


def test_parse_windows_ping_failure() -> None:
    sample = """
Ping statistics for 192.0.2.1:
    Packets: Sent = 3, Received = 0, Lost = 3 (100% loss),
"""
    stats = parse_windows_ping("192.0.2.1", sample, 1)
    assert stats.reachable is False
    assert stats.packet_loss_pct == 100.0


def test_parse_unix_ping_success() -> None:
    sample = """
PING 1.1.1.1 (1.1.1.1) 56(84) bytes of data.
--- 1.1.1.1 ping statistics ---
3 packets transmitted, 3 received, 0% packet loss, time 2003ms
rtt min/avg/max/mdev = 10.1/12.4/15.2/2.1 ms
"""
    stats = parse_unix_ping("1.1.1.1", sample, 0)
    assert stats.reachable is True
    assert stats.received == 3
    assert stats.packet_loss_pct == 0.0
    assert stats.avg_latency_ms == 12.4


def test_parse_unix_ping_permission_denied() -> None:
    stats = parse_unix_ping("1.1.1.1", "ping: socket: Operation not permitted", 2)
    assert stats.reachable is False
    assert stats.needs_root is True


def test_parse_windows_and_unix_traceroute() -> None:
    win_out = """
  1     2 ms     1 ms     2 ms  192.168.1.1
  2     *        *        *     Request timed out.
  3    15 ms    14 ms    16 ms  1.1.1.1
"""
    win_hops = parse_windows_traceroute(win_out)
    assert len(win_hops) == 3
    assert win_hops[0] == {"hop": 1, "host": "192.168.1.1", "latency_ms": 1.67}
    assert win_hops[1] == {"hop": 2, "host": "*", "latency_ms": None}
    assert win_hops[2] == {"hop": 3, "host": "1.1.1.1", "latency_ms": 15.0}

    unix_out = """
 1  192.168.1.1  1.234 ms  1.456 ms
 2  * * *
 3  1.1.1.1  12.000 ms  14.000 ms
"""
    unix_hops = parse_unix_traceroute(unix_out)
    assert len(unix_hops) == 3
    assert unix_hops[0]["host"] == "192.168.1.1"
    assert unix_hops[1]["host"] == "*"
    assert unix_hops[2]["latency_ms"] == 13.0


def test_parse_android_ifconfig() -> None:
    sample = """
lo        Link encap:Local Loopback
          inet addr:127.0.0.1  Mask:255.0.0.0
          UP LOOPBACK RUNNING  MTU:65536  Metric:1

wlan0     Link encap:UNSPEC
          inet addr:192.168.1.55  Bcast:192.168.1.255  Mask:255.255.255.0
          inet6 addr: fe80::1234/64 Scope: Link
          UP BROADCAST RUNNING MULTICAST  MTU:1500  Metric:1
"""
    ifaces = parse_android_ifconfig(sample)
    assert len(ifaces) == 2
    assert ifaces[0].name == "lo"
    assert ifaces[0].is_loopback is True
    assert ifaces[1].name == "wlan0"
    assert ifaces[1].is_up is True
    assert ifaces[1].ipv4 == ["192.168.1.55"]
    assert ifaces[1].ipv6 == ["fe80::1234"]


def test_android_adapter_default_route_fallback_and_dispatch(monkeypatch) -> None:
    monkeypatch.setenv("TERMUX_VERSION", "0.118.0")
    with patch("netdiag.platform.base.platform.system", return_value="Linux"):
        adapter = get_platform_adapter()
        assert isinstance(adapter, AndroidAdapter)

    with patch(
        "netdiag.platform.linux.run_command",
        return_value=CommandResult(returncode=0, stdout="", stderr=""),
    ), patch(
        "netdiag.platform.android.run_command",
        return_value=CommandResult(
            returncode=0,
            stdout="1.1.1.1 via 10.0.0.1 dev rmnet_data0 src 10.0.0.2 uid 10123",
            stderr="",
        ),
    ):
        route = AndroidAdapter().get_default_route()
        assert route.gateway == "10.0.0.1"
        assert route.interface == "rmnet_data0"
