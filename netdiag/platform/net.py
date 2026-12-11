"""Shared stdlib networking and subprocess utilities with strict timeouts."""

from __future__ import annotations

import random
import socket
import ssl
import struct
import subprocess
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class CommandResult:
    """Result of running an external command with a timeout."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def combined(self) -> str:
        parts = [p for p in (self.stdout.strip(), self.stderr.strip()) if p]
        return "\n".join(parts)


def run_command(args: list[str], timeout: float = 5.0) -> CommandResult:
    """Execute a subprocess safely with a strict timeout."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return CommandResult(
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return CommandResult(
            returncode=-1,
            stdout=stdout,
            stderr=stderr or f"Command timed out after {timeout}s",
            timed_out=True,
        )
    except FileNotFoundError:
        return CommandResult(returncode=127, stdout="", stderr=f"Command not found: {args[0]}")


def resolve_system_dns(domain: str, timeout: float = 3.0) -> tuple[list[str], float, str | None]:
    """Resolve a domain using the OS/system resolver with a timeout.

    Returns (ips, latency_ms, error_message).
    """
    start = time.perf_counter()
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(socket.getaddrinfo, domain, None, socket.AF_INET)
    try:
        infos = future.result(timeout=timeout)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        ips = sorted({str(info[4][0]) for info in infos if info[4]})
        return ips, elapsed_ms, None
    except FuturesTimeoutError:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return [], elapsed_ms, f"System DNS lookup timed out after {timeout}s"
    except OSError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return [], elapsed_ms, str(exc)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def _encode_dns_name(domain: str) -> bytes:
    labels = [part.encode("ascii") for part in domain.strip(".").split(".") if part]
    return b"".join(bytes([len(label)]) + label for label in labels) + b"\x00"


def _skip_dns_name(packet: bytes, offset: int) -> int:
    while offset < len(packet):
        length = packet[offset]
        if length == 0:
            return offset + 1
        if (length & 0xC0) == 0xC0:
            return offset + 2
        offset += 1 + length
    return offset


def resolve_udp_dns(
    domain: str,
    nameserver: str = "1.1.1.1",
    timeout: float = 3.0,
) -> tuple[list[str], float, str | None]:
    """Send a raw UDP DNS A-record query to a specific nameserver (stdlib only).

    Returns (ips, latency_ms, error_message).
    """
    tx_id = random.randint(0, 65535)
    header = struct.pack("!HHHHHH", tx_id, 0x0100, 1, 0, 0, 0)
    question = _encode_dns_name(domain) + struct.pack("!HH", 1, 1)
    query = header + question

    start = time.perf_counter()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        try:
            sock.sendto(query, (nameserver, 53))
            data, _ = sock.recvfrom(4096)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
        except OSError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return [], elapsed_ms, str(exc)

    if len(data) < 12:
        return [], elapsed_ms, "Malformed DNS response"

    resp_id, flags, qdcount, ancount, _, _ = struct.unpack("!HHHHHH", data[:12])
    if resp_id != tx_id:
        return [], elapsed_ms, "Mismatched DNS transaction ID"
    rcode = flags & 0x0F
    if rcode != 0:
        return [], elapsed_ms, f"DNS error RCODE={rcode}"

    offset = 12
    for _ in range(qdcount):
        offset = _skip_dns_name(data, offset) + 4

    ips: list[str] = []
    for _ in range(ancount):
        if offset >= len(data):
            break
        offset = _skip_dns_name(data, offset)
        if offset + 10 > len(data):
            break
        rtype, _rclass, _ttl, rdlength = struct.unpack("!HHIH", data[offset : offset + 10])
        offset += 10
        rdata = data[offset : offset + rdlength]
        offset += rdlength
        if rtype == 1 and rdlength == 4:
            ips.append(socket.inet_ntoa(rdata))

    if not ips:
        return [], elapsed_ms, "No A records returned"
    return sorted(set(ips)), elapsed_ms, None


@dataclass
class HttpProbeResult:
    """Result of a raw TCP + optional TLS + HTTP GET probe."""

    url: str
    tcp_connected: bool
    tcp_ms: float | None = None
    tls_valid: bool | None = None
    tls_expires_in_days: int | None = None
    tls_error: str | None = None
    status_code: int | None = None
    total_ms: float = 0.0
    error: str | None = None
    raw_output: str = ""


def probe_http(url: str, timeout: float = 5.0) -> HttpProbeResult:
    """Open TCP connection, verify TLS (if HTTPS), and send an HTTP/1.1 GET request."""
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower() or "https"
    host = parsed.hostname or ""
    port = parsed.port or (443 if scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    if not host:
        return HttpProbeResult(url=url, tcp_connected=False, error="Invalid URL: missing host")

    start = time.perf_counter()
    try:
        raw_sock = socket.create_connection((host, port), timeout=timeout)
    except OSError as exc:
        elapsed = (time.perf_counter() - start) * 1000.0
        return HttpProbeResult(
            url=url,
            tcp_connected=False,
            total_ms=elapsed,
            error=f"TCP connection failed: {exc}",
        )

    tcp_ms = (time.perf_counter() - start) * 1000.0
    tls_valid: bool | None = None
    tls_expires_in_days: int | None = None
    tls_error: str | None = None
    sock: socket.socket = raw_sock

    try:
        sock.settimeout(timeout)
        if scheme == "https":
            ctx = ssl.create_default_context()
            try:
                tls_sock = ctx.wrap_socket(raw_sock, server_hostname=host)
                sock = tls_sock
                tls_valid = True
                cert = tls_sock.getpeercert()
                not_after = cert.get("notAfter") if cert else None
                if isinstance(not_after, str):
                    exp_dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                    tls_expires_in_days = (exp_dt - datetime.now(timezone.utc)).days
            except ssl.SSLError as exc:
                elapsed = (time.perf_counter() - start) * 1000.0
                return HttpProbeResult(
                    url=url,
                    tcp_connected=True,
                    tcp_ms=tcp_ms,
                    tls_valid=False,
                    tls_error=str(exc),
                    total_ms=elapsed,
                    error=f"TLS verification failed: {exc}",
                )

        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}\r\n"
            f"User-Agent: netdiag/0.1\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii")
        sock.sendall(request)

        chunks: list[bytes] = []
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
            if sum(len(c) for c in chunks) > 16384:
                break

        total_ms = (time.perf_counter() - start) * 1000.0
        raw_resp = b"".join(chunks).decode("iso-8859-1", errors="replace")
        header_block = raw_resp.split("\r\n\r\n", 1)[0]
        status_line = header_block.splitlines()[0] if header_block else ""
        status_code: int | None = None
        parts = status_line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            status_code = int(parts[1])

        return HttpProbeResult(
            url=url,
            tcp_connected=True,
            tcp_ms=tcp_ms,
            tls_valid=tls_valid,
            tls_expires_in_days=tls_expires_in_days,
            tls_error=tls_error,
            status_code=status_code,
            total_ms=total_ms,
            raw_output=header_block,
        )
    except OSError as exc:
        total_ms = (time.perf_counter() - start) * 1000.0
        return HttpProbeResult(
            url=url,
            tcp_connected=True,
            tcp_ms=tcp_ms,
            tls_valid=tls_valid,
            tls_expires_in_days=tls_expires_in_days,
            total_ms=total_ms,
            error=f"HTTP request failed: {exc}",
        )
    finally:
        sock.close()
