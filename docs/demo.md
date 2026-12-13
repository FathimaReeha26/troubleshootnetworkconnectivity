# netdiag Failure Diagnosis Demo

This short demo shows how `netdiag` diagnoses a real failure safely without changing any system settings.

## 1. Run a failing check against a safe unreachable target

Use the RFC 2606 reserved `.invalid` domain, which is guaranteed not to exist:

```bash
netdiag check dns nonexist.invalid
```

Actual output:

```text
                          netdiag Connectivity Report
┌───────┬────────┬─────────────────────────────┬──────────────────────────────┐
│ Check │ Status │ Key Metric                  │ Details                      │
├───────┼────────┼─────────────────────────────┼──────────────────────────────┤
│ dns   │  FAIL  │ sys: None ms | 1.1.1.1:     │ Both system DNS and public   │
│       │        │ None ms                     │ resolver 1.1.1.1 failed.     │
└───────┴────────┴─────────────────────────────┴──────────────────────────────┘
┌─────────────────────────────── Likely cause ────────────────────────────────┐
│ dns: Both system DNS and public resolver 1.1.1.1 failed.                    │
└─────────────────────────────────────────────────────────────────────────────┘
┌─────────────────────────── Suggested next steps ────────────────────────────┐
│ • Check DNS server configuration, UDP port 53 access, or captive portal     │
│ login.                                                                      │
└─────────────────────────────────────────────────────────────────────────────┘
```

Exit code: `2` (hard failure).

## 2. How the first failing layer works in a full scan

When you run `netdiag` (with no arguments), it runs all 7 core checks concurrently and orders them from the bottom of the network stack upward:

1. `interfaces` (local network adapter & IP)
2. `gateway` (local router ping)
3. `ip_reachability` (public IP ping to `1.1.1.1` / `8.8.8.8`)
4. `dns` (domain name resolution)
5. `routing_mtu` (default route & Don't-Fragment packet size)
6. `http` (TCP, TLS certificate, and HTTP response)
7. `proxy_vpn` (proxy env vars & VPN/tunnel interfaces)

In a real outage where `interfaces`, `gateway`, and `ip_reachability` all **PASS** but `dns` and `http` both **FAIL**, `netdiag` reports `dns` as the **Likely cause** because `http` depends on `dns`—so fixing DNS is the root step rather than chasing HTTP symptoms.
