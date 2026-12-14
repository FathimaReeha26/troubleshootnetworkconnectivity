import React from "react";
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  Bar,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

function StatusCard({ title, status, value, subtitle }) {
  const badgeStatus = status || "PENDING";
  return (
    <div className="card" style={{ marginBottom: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
        <span className="muted">{title}</span>
        <span className={`badge badge-${badgeStatus}`}>{badgeStatus}</span>
      </div>
      <div style={{ fontSize: "1.25rem", fontWeight: 700 }}>{value}</div>
      {subtitle && <div className="muted" style={{ marginTop: 4 }}>{subtitle}</div>}
    </div>
  );
}

export default function DashboardPage({ latestMetrics, latencySeries, lossSeries, latestScan, events }) {
  const scanResults = {};
  (latestScan?.results || []).forEach((r) => {
    scanResults[r.name] = r;
  });

  const gwMetric = latestMetrics?.gateway_latency_ms;
  const gwLossMetric = latestMetrics?.gateway_packet_loss_pct;
  const dnsSysMetric = latestMetrics?.dns_system_ms;
  const dnsPubMetric = latestMetrics?.dns_public_ms;

  const gwCheck = scanResults.gateway;
  const dnsCheck = scanResults.dns;
  const ipCheck = scanResults.ip_reachability;
  const vpnCheck = scanResults.proxy_vpn;

  const gwLatency = gwMetric?.value ?? gwCheck?.metrics?.latency_ms;
  const gwLoss = gwLossMetric?.value ?? gwCheck?.metrics?.packet_loss_pct;
  const gwStatus = gwMetric?.status ?? gwCheck?.status;

  const sysDnsMs = dnsSysMetric?.value ?? dnsCheck?.metrics?.system_avg_ms;
  const pubDnsMs = dnsPubMetric?.value ?? dnsCheck?.metrics?.public_avg_ms;
  const dnsStatus = dnsSysMetric?.status ?? dnsCheck?.status;

  // Merge latency & loss series by timestamp for Recharts
  const lossByTs = new Map((lossSeries || []).map((p) => [p.timestamp, p.value]));
  const chartData = (latencySeries || []).map((p) => ({
    time: new Date(p.timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
    latency_ms: p.value,
    loss_pct: lossByTs.get(p.timestamp) ?? 0,
  }));

  return (
    <div>
      <div className="grid-4">
        <StatusCard
          title="Gateway"
          status={gwStatus}
          value={gwLatency != null ? `${gwLatency} ms` : "No sample"}
          subtitle={gwLoss != null ? `Packet loss: ${gwLoss}%` : "Enable --sample or run scan"}
        />
        <StatusCard
          title="DNS"
          status={dnsStatus}
          value={sysDnsMs != null ? `${sysDnsMs} ms` : "No sample"}
          subtitle={pubDnsMs != null ? `1.1.1.1: ${pubDnsMs} ms` : "System vs public resolver"}
        />
        <StatusCard
          title="Internet Reachability"
          status={ipCheck?.status}
          value={
            ipCheck?.metrics?.avg_latency_ms != null
              ? `${ipCheck.metrics.avg_latency_ms} ms`
              : ipCheck?.status || "Not scanned"
          }
          subtitle={ipCheck ? `${ipCheck.metrics?.reachable_count ?? 0} public IPs reachable` : "Run a diagnosis scan"}
        />
        <StatusCard
          title="VPN / Proxy State"
          status={vpnCheck?.status}
          value={vpnCheck ? (vpnCheck.metrics?.active ? "Active" : "None") : "Not scanned"}
          subtitle={
            vpnCheck?.metrics?.vpn_interfaces?.length
              ? `Tunnel: ${vpnCheck.metrics.vpn_interfaces.join(", ")}`
              : "No tunnel or proxy env"
          }
        />
      </div>

      <div className="card">
        <h3>Gateway Latency &amp; Packet Loss</h3>
        {chartData.length === 0 ? (
          <div className="muted">
            No time-series samples yet. Start the server with <code>netdiag serve --sample</code> to collect metrics.
          </div>
        ) : (
          <div style={{ width: "100%", height: 280 }}>
            <ResponsiveContainer>
              <ComposedChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="time" stroke="var(--muted)" fontSize={12} />
                <YAxis yAxisId="left" stroke="var(--accent)" fontSize={12} unit=" ms" />
                <YAxis yAxisId="right" orientation="right" stroke="var(--fail)" fontSize={12} domain={[0, 100]} unit="%" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--surface)",
                    borderColor: "var(--border)",
                    color: "var(--text)",
                  }}
                />
                <Legend />
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="latency_ms"
                  name="Latency (ms)"
                  stroke="var(--accent)"
                  strokeWidth={2}
                  dot={false}
                />
                <Bar
                  yAxisId="right"
                  dataKey="loss_pct"
                  name="Packet Loss (%)"
                  fill="var(--chart-loss-fill)"
                  barSize={12}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>DNS Resolver Comparison</h3>
          <table className="table">
            <thead>
              <tr>
                <th>Resolver</th>
                <th>Avg Timing</th>
                <th>State</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>System Resolver</td>
                <td>{sysDnsMs != null ? `${sysDnsMs} ms` : "—"}</td>
                <td>
                  <span className={`badge badge-${dnsStatus || "PENDING"}`}>
                    {dnsCheck?.metrics?.system_ok === false ? "FAIL" : dnsStatus || "PENDING"}
                  </span>
                </td>
              </tr>
              <tr>
                <td>Public (1.1.1.1)</td>
                <td>{pubDnsMs != null ? `${pubDnsMs} ms` : "—"}</td>
                <td>
                  <span className={`badge badge-${dnsPubMetric?.status || dnsStatus || "PENDING"}`}>
                    {dnsCheck?.metrics?.public_ok === false ? "FAIL" : dnsPubMetric?.status || dnsStatus || "PENDING"}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className="card">
          <h3>Incident Timeline</h3>
          {(!events || events.length === 0) ? (
            <div className="muted">No status transitions recorded yet.</div>
          ) : (
            <div className="timeline">
              {events.map((ev, idx) => (
                <div key={ev.id || idx} className="timeline-item">
                  <div>
                    <strong>{ev.component}</strong>{" "}
                    <span className="muted">
                      {ev.old_status || "INIT"} → {ev.new_status}
                    </span>
                    <div className="muted">{ev.message}</div>
                  </div>
                  <div style={{ textAlign: "right", flexShrink: 0 }}>
                    <span className={`badge badge-${ev.new_status}`}>{ev.new_status}</span>
                    <div className="muted" style={{ fontSize: "0.75rem", marginTop: 4 }}>
                      {new Date(ev.timestamp).toLocaleTimeString()}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
