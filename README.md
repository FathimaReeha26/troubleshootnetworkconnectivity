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
# Linux / macOS:
python3 -m venv .venv
source .venv/bin/activate

# Windows PowerShell:
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Windows Command Prompt (cmd.exe):
python -m venv .venv
.venv\Scripts\activate.bat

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

Captured from `netdiag --verbose` (see [docs/sample-output.txt](docs/sample-output.txt) for the full output including raw OS command panels, and [docs/demo.md](docs/demo.md) for a safe failure-diagnosis demo):

```text
                                    netdiag Connectivity Report                                    
┌─────────────────┬────────┬─────────────────────────────┬────────────────────────────┬───────────┐
│ Check           │ Status │ Key Metric                  │ Details                    │ Time (ms) │
├─────────────────┼────────┼─────────────────────────────┼────────────────────────────┼───────────┤
│ interfaces      │  PASS  │ 2 active                    │ Active interface(s):       │     339.4 │
│                 │        │                             │ Ethernet 2 (192.168.56.1), │           │
│                 │        │                             │ Wi-Fi (172.20.10.3).       │           │
│ gateway         │  PASS  │ 172.20.10.1 (4.0 ms, 0.0%   │ Gateway 172.20.10.1        │    2151.3 │
│                 │        │ loss)                       │ reachable (avg 4.0 ms, 0%  │           │
│                 │        │                             │ loss).                     │           │
│ ip_reachability │  PASS  │ 60.0 ms, 0.0% loss          │ Public IPs reachable (avg  │    4272.4 │
│                 │        │                             │ 60.0 ms, 0% loss).         │           │
│ dns             │  PASS  │ sys: 63.15 ms | 1.1.1.1:    │ DNS OK (system avg 63.15   │     374.0 │
│                 │        │ 61.07 ms                    │ ms, 1.1.1.1 avg 61.07 ms). │           │
│ routing_mtu     │  WARN  │ 172.20.10.1 (DF fail)       │ Route via 172.20.10.1      │    5885.8 │
│                 │        │                             │ (172.20.10.3) OK, but      │           │
│                 │        │                             │ 1472-byte DF ping failed   │           │
│                 │        │                             │ while 64-byte succeeded.   │           │
│ http            │  WARN  │ failed (340.67 ms)          │ HTTP/HTTPS partially       │     683.6 │
│                 │        │                             │ degraded (TLS failed:      │           │
│                 │        │                             │ https://example.com).      │           │
│ proxy_vpn       │  PASS  │ none                        │ No proxy environment       │     335.8 │
│                 │        │                             │ variables or active        │           │
│                 │        │                             │ VPN/tunnel interfaces      │           │
│                 │        │                             │ detected.                  │           │
└─────────────────┴────────┴─────────────────────────────┴────────────────────────────┴───────────┘
┌───────────────────────────────────────── Likely cause ──────────────────────────────────────────┐
│ No hard failures detected, but one or more checks reported warnings.                            │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
┌───────────────────────────────────── Suggested next steps ──────────────────────────────────────┐
│ • Possible MTU/fragmentation issue; try lowering MTU (e.g., 1400 or 1280 for VPN/PPPoE).        │
│ • Inspect failing target(s) or proxy/TLS interception settings.                                 │
└─────────────────────────────────────────────────────────────────────────────────────────────────┘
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

## Limitations

- **ICMP permissions on Linux:** `gateway`, `ip_reachability`, and `routing_mtu` invoke the system `ping` binary. If `ping` lacks `CAP_NET_RAW` or unprivileged ICMP group permissions, those checks report `needs_root: true` and explain the permission requirement.
- **Optional traceroute:** `traceroute` is not included in the default scan unless requested (`netdiag trace <host>` or `include_traceroute=True` in `POST /scans`) and returns `SKIPPED` when `traceroute`/`tracert` is unavailable.
- **Automated fixes:** `netdiag fix` only automates DNS cache flushes (`ipconfig /flushdns` on Windows, `dscacheutil -flushcache` on macOS, `resolvectl flush-caches` on Linux) and Windows DHCP renewal (`ipconfig /renew`). Other checks return manual remediation steps.
- **OS command output parsing:** Platform adapters rely on standard `netsh`/`route`/`ping`/`tracert` (Windows), `ip`/`ping`/`traceroute` (Linux), and `ifconfig`/`route`/`ping`/`traceroute` (macOS) output formats.

## Privacy and safety

- **Read-only by default:** All diagnostic checks only inspect local interface/route state and run bounded-timeout probes. System settings are never changed unless you explicitly run `netdiag fix <check>` and confirm at the prompt (or pass `--yes`).
- **No fix endpoints over HTTP:** `netdiag fix` is CLI-only; no HTTP route in `netdiag/api/app.py` can trigger system changes.
- **Localhost binding & auth:** `netdiag serve` binds to `127.0.0.1:8000` by default and refuses to bind to non-loopback addresses without `--auth-token <token>`.
- **Opt-in sampler & local storage:** The background sampler (`--sample`) is disabled by default. When enabled, it only runs gateway ICMP pings and DNS lookups (no HTTP probes) and stores results locally in SQLite (`netdiag.db` by default) with automatic retention pruning (`--retention-days 7` by default).
