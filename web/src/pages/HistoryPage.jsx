import React, { useEffect, useState } from "react";

function statusFromExitCode(code) {
  if (code === 0) return "PASS";
  if (code === 1) return "WARN";
  if (code === 2) return "FAIL";
  return "PENDING";
}

export default function HistoryPage() {
  const [scans, setScans] = useState([]);
  const [filter, setFilter] = useState("ALL");
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(false);

  async function loadHistory(statusFilter) {
    setLoading(true);
    try {
      const qs = statusFilter && statusFilter !== "ALL" ? `?status=${statusFilter}` : "";
      const resp = await fetch(`/history${qs}`);
      if (resp.ok) {
        const data = await resp.json();
        setScans(data.scans || []);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadHistory(filter);
  }, [filter]);

  async function openDetails(scanId) {
    const resp = await fetch(`/scans/${scanId}`);
    if (resp.ok) {
      setSelected(await resp.json());
    }
  }

  return (
    <div>
      <div className="card" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
        <h2 style={{ margin: 0 }}>Scan History</h2>
        <div style={{ display: "flex", gap: 8 }}>
          {["ALL", "PASS", "WARN", "FAIL"].map((st) => (
            <button
              key={st}
              className={filter === st ? "btn" : "btn-secondary"}
              onClick={() => setFilter(st)}
            >
              {st}
            </button>
          ))}
        </div>
      </div>

      <div className="card">
        {loading ? (
          <div className="muted">Loading scan history...</div>
        ) : scans.length === 0 ? (
          <div className="muted">No scans found for filter "{filter}".</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Scan ID</th>
                <th>Timestamp</th>
                <th>Status</th>
                <th>Likely Cause</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {scans.map((s) => {
                const st = statusFromExitCode(s.exit_code);
                return (
                  <tr key={s.id}>
                    <td><code>{s.id}</code></td>
                    <td>{new Date(s.created_at).toLocaleString()}</td>
                    <td><span className={`badge badge-${st}`}>{st}</span></td>
                    <td className="muted">{s.likely_cause_layer ? `${s.likely_cause_layer}: ${s.likely_cause}` : "—"}</td>
                    <td style={{ textAlign: "right" }}>
                      <button className="btn-secondary" onClick={() => openDetails(s.id)}>
                        Details
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {selected && (
        <div className="card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h3>Scan <code>{selected.id}</code></h3>
            <button className="btn-secondary" onClick={() => setSelected(null)}>Close</button>
          </div>
          <div className="checklist">
            {(selected.results || []).map((r) => (
              <div key={r.name} className={`check-row status-${r.status}`}>
                <div>
                  <strong>{r.name}</strong>
                  <div className="muted">{r.message}</div>
                </div>
                <span className={`badge badge-${r.status}`}>{r.status}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
