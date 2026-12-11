import React, { useEffect, useRef, useState } from "react";

const CORE_CHECKS = [
  "interfaces",
  "gateway",
  "ip_reachability",
  "dns",
  "routing_mtu",
  "http",
  "proxy_vpn",
];

export default function DiagnosePage({ onScanComplete }) {
  const [running, setRunning] = useState(false);
  const [includeTrace, setIncludeTrace] = useState(false);
  const [checks, setChecks] = useState({});
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const sourceRef = useRef(null);

  useEffect(() => {
    return () => {
      if (sourceRef.current) {
        sourceRef.current.close();
      }
    };
  }, []);

  async function runDiagnosis() {
    if (sourceRef.current) {
      sourceRef.current.close();
    }
    setError(null);
    setReport(null);
    setChecks({});
    setRunning(true);

    try {
      const resp = await fetch("/scans", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ include_traceroute: includeTrace }),
      });
      if (!resp.ok) {
        const errBody = await resp.json().catch(() => ({}));
        throw new Error(errBody.detail || `HTTP ${resp.status}`);
      }
      const { scan_id } = await resp.json();

      const es = new EventSource(`/scans/${scan_id}/events`);
      sourceRef.current = es;

      es.addEventListener("check", (ev) => {
        const data = JSON.parse(ev.data);
        setChecks((prev) => ({ ...prev, [data.name]: data }));
      });

      es.addEventListener("complete", (ev) => {
        const finalReport = JSON.parse(ev.data);
        setReport(finalReport);
        setRunning(false);
        es.close();
        if (onScanComplete) {
          onScanComplete(finalReport);
        }
      });

      es.onerror = () => {
        setRunning(false);
        es.close();
      };
    } catch (err) {
      setError(err.message || "Failed to start diagnosis");
      setRunning(false);
    }
  }

  const expectedOrder = includeTrace ? [...CORE_CHECKS, "traceroute"] : CORE_CHECKS;
  const causeStatus = report?.likely_cause_layer
    ? "FAIL"
    : report?.exit_code === 1
      ? "WARN"
      : report
        ? "PASS"
        : null;

  return (
    <div>
      <div className="card" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div>
          <h2>Network Stack Diagnosis</h2>
          <div className="muted">
            Runs bottom-up checks from interfaces and gateway to DNS, MTU, and HTTPS.
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <label className="muted" style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={includeTrace}
              onChange={(e) => setIncludeTrace(e.target.checked)}
              disabled={running}
            />
            Include traceroute
          </label>
          <button className="btn" onClick={runDiagnosis} disabled={running}>
            {running ? "Running diagnosis..." : "Run diagnosis"}
          </button>
        </div>
      </div>

      {error && (
        <div className="card" style={{ borderColor: "var(--fail)" }}>
          <strong style={{ color: "var(--fail)" }}>Error:</strong> {error}
        </div>
      )}

      {report && (
        <div className={`card likely-card status-${causeStatus}`}>
          <h3>Likely Cause</h3>
          {report.likely_cause_layer ? (
            <p style={{ margin: "4px 0" }}>
              <strong style={{ color: "var(--fail)" }}>{report.likely_cause_layer}:</strong>{" "}
              {report.likely_cause}
            </p>
          ) : report.exit_code === 1 ? (
            <p style={{ margin: "4px 0" }}>
              No hard failures detected, but one or more checks reported warnings.
            </p>
          ) : (
            <p style={{ margin: "4px 0" }}>All checks passed. Connectivity looks healthy.</p>
          )}

          {report.suggested_next_steps?.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <div className="muted" style={{ marginBottom: 4 }}>Suggested next steps:</div>
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {report.suggested_next_steps.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <div className="card">
        <h3>Live Checklist</h3>
        <div className="checklist">
          {expectedOrder.map((name) => {
            const item = checks[name];
            const status = item ? item.status : running ? "PENDING" : "PENDING";
            return (
              <div key={name} className={`check-row status-${item ? item.status : "PENDING"}`}>
                <div>
                  <strong style={{ textTransform: "capitalize" }}>
                    {name.replace("_", " ")}
                  </strong>
                  <div className="muted">
                    {item
                      ? item.message
                      : running
                        ? "Checking..."
                        : "Waiting to run"}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  {item?.duration_ms != null && (
                    <span className="muted">{Math.round(item.duration_ms)} ms</span>
                  )}
                  <span className={`badge badge-${status}`}>{status}</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
