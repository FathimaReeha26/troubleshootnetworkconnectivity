# netdiag

**netdiag** is a cross-platform (Linux, macOS, Windows) network connectivity diagnostic tool with a CLI, a local FastAPI + SSE web API, an opt-in background sampler, and a React + Vite live dashboard—all powered by one core diagnostic engine.

## Architecture

```text
CLI (argparse) ───┐
                  ├──> netdiag core (checks, runner, result models, sampler)
FastAPI + SSE ────┘
        ▲
        │ JSON + Server-Sent Events
Frontend (React + Vite in web/)
```

- All check logic lives in `netdiag/checks/` and returns structured `CheckResult` objects without printing to the console.
- OS-specific inspection (`netsh`/`route`/`tracert` on Windows, `ip`/`ping`/`traceroute` on Linux, `ifconfig`/`route`/`ping`/`traceroute` on macOS) lives behind `PlatformAdapter` in `netdiag/platform/`.
- All network operations enforce strict timeouts and are read-only by default.

## Installation

### Python (Core, CLI, and Web API)

Requires **Python 3.11+**.

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
source .venv/bin/activate

# Install CLI + Web API + test dependencies
pip install -e ".[api,dev]"
```

### Frontend (`web/`)

Requires **Node.js 18+** and `npm`.

```bash
cd web
npm install
```

## CLI Usage

```bash
# Run all core checks and print a color-coded summary
netdiag

# Run a single check
netdiag check dns
netdiag check http https://example.com

# Run traceroute to a host
netdiag trace 1.1.1.1

# Machine-readable JSON or verbose raw output + timings
netdiag --json
netdiag --verbose

# Show a suggested fix and ask for confirmation before changing anything
netdiag fix dns
```

### Exit Codes
- `0`: All checks passed (or skipped)
- `1`: One or more warnings, no failures
- `2`: One or more failures

### Sample Output

```text
                          netdiag Connectivity Report
┌─────────────────┬────────┬─────────────────────────┬────────────────────────┐
│ Check           │ Status │ Key Metric              │ Details                │
├─────────────────┼────────┼─────────────────────────┼────────────────────────┤
│ interfaces      │  PASS  │ 1 active                │ Active interface(s):   │
│                 │        │                         │ Wi-Fi (192.168.1.42).  │
│ gateway         │  PASS  │ 192.168.1.1 (2.1 ms,    │ Gateway 192.168.1.1    │
│                 │        │ 0.0% loss)              │ reachable (0% loss).   │
│ ip_reachability │  PASS  │ 14.2 ms, 0.0% loss      │ Public IPs reachable.  │
│ dns             │  FAIL  │ sys: None | 1.1.1.1:    │ Both system DNS and    │
│                 │        │ None                    │ 1.1.1.1 failed.        │
...
└─────────────────┴────────┴─────────────────────────┴────────────────────────┘
┌─────────────────────────────── Likely cause ────────────────────────────────┐
│ dns: Both system DNS and public resolver 1.1.1.1 failed.                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Running the Web API and Dashboard

Start the FastAPI server (binds to `127.0.0.1:8000` by default):

```bash
netdiag serve
```

To enable the opt-in background sampler (gateway ICMP ping + DNS lookups every 30s, stored in SQLite with 7-day retention pruning):

```bash
netdiag serve --sample --sample-interval 30 --retention-days 7
```

> **Security:** `netdiag fix` is never exposed over HTTP. Binding outside `127.0.0.1` requires `--auth-token <token>`.

In a second terminal, start the React dashboard:

```bash
cd web
npm run dev
```

Open `http://127.0.0.1:5173` in your browser to use the **Diagnose**, **Dashboard**, and **History** views.

## How the Diagnosis Logic Works

`DiagnosticRunner` executes independent checks concurrently via a thread pool, then orders results from the bottom of the network stack upward:

1. `interfaces` — Up/down state and non-loopback IP addresses
2. `gateway` — Default gateway detection, ICMP latency, packet loss
3. `ip_reachability` — Direct ICMP pings to `1.1.1.1` and `8.8.8.8`
4. `dns` — System resolver vs. public `1.1.1.1` lookup timings
5. `routing_mtu` — Default route and Don't-Fragment (DF) path MTU pings
6. `http` — TCP connect, TLS certificate validity/expiry, and HTTP GET timing
7. `proxy_vpn` — Proxy environment variables and active VPN/tunnel interfaces
8. `traceroute` *(optional)* — Per-hop latency trace (`SKIPPED` if unavailable)

Because upper layers depend on lower layers, **Likely cause** is set to the **first `FAIL`** in this dependency order. For example, if `ip_reachability` passes but `dns` and `http` both fail, `netdiag` identifies `dns` as the likely root cause rather than blaming HTTP.

## Running Tests

```bash
pytest -v
```

Integration tests marked `@pytest.mark.integration` automatically skip when offline.
