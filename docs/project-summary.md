# netdiag — Project Summary

## The Problem
When an internet connection breaks, most people see only the final symptom—a browser error or a timed-out app—without knowing which layer of the network stack actually failed. Manually running `ipconfig`/`ifconfig`, `ping`, `nslookup`, `tracert`, and `curl` takes time and requires interpreting raw OS-specific text.

## Layered Diagnosis Approach
`netdiag` automates troubleshooting by running read-only checks concurrently and ordering the results from the bottom of the network stack upward:

1. **Interfaces** (active non-loopback adapters and IP addresses)
2. **Gateway** (default router reachability, latency, and packet loss)
3. **IP Reachability** (direct ICMP pings to `1.1.1.1` and `8.8.8.8`)
4. **DNS** (system resolver vs. public `1.1.1.1` lookup timings)
5. **Routing & MTU** (default route and Don't-Fragment path MTU ping)
6. **HTTP / TLS** (TCP handshake, TLS certificate validity/expiry, and HTTP status)
7. **Proxy & VPN** (proxy environment variables and active VPN/tunnel interfaces)
8. **Traceroute** *(optional)* (per-hop latency trace)

Because upper layers depend on lower ones, `netdiag` identifies the **first `FAIL`** in this order as the likely root cause, returning standard exit codes (`0` pass, `1` warn, `2` fail).

## Architecture
A single Python core (`netdiag/checks/`, `netdiag/runner.py`, `netdiag/models.py`) powers two interfaces:
- **CLI (`netdiag/cli.py`)**: Rich terminal tables, `--json`, `--verbose`, `trace`, and interactive `fix` commands that always ask for confirmation before running OS commands.
- **Web API & Dashboard (`netdiag/api/app.py`, `web/`)**: A local FastAPI server (bound to `127.0.0.1:8000` by default) with Server-Sent Events for live scan progress, SQLite storage, an opt-in background gateway/DNS sampler with retention pruning, and a React + Vite dashboard. Fix actions are never exposed over HTTP.

## Testing & Known Limitations
The test suite (`50` pytest tests) covers all check parsers, runner ordering, CLI exit codes and confirmation prompts, SQLite storage, sampler behavior with a fake clock and retention pruning, API endpoints, and a live network integration test that skips automatically when offline. Known limitations include Linux raw-socket ICMP restrictions when `ping` lacks `CAP_NET_RAW` (reported via `needs_root`), OS-specific output parsing differences, and `netdiag fix` only automating DNS cache flushes and Windows DHCP renewal.
