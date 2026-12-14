import React, { useCallback, useEffect, useState } from "react";
import DashboardPage from "./pages/DashboardPage.jsx";
import DiagnosePage from "./pages/DiagnosePage.jsx";
import HistoryPage from "./pages/HistoryPage.jsx";
import { useTheme } from "./theme.js";

export default function App() {
  const { theme, toggleTheme } = useTheme();
  const [tab, setTab] = useState("diagnose");
  const [paused, setPaused] = useState(false);
  const [latestMetrics, setLatestMetrics] = useState({});
  const [latencySeries, setLatencySeries] = useState([]);
  const [lossSeries, setLossSeries] = useState([]);
  const [latestScan, setLatestScan] = useState(null);
  const [events, setEvents] = useState([]);

  const refreshDashboard = useCallback(async () => {
    try {
      const [mRes, latRes, lossRes, histRes, evRes] = await Promise.all([
        fetch("/metrics/latest"),
        fetch("/metrics/series?metric=gateway_latency_ms"),
        fetch("/metrics/series?metric=gateway_packet_loss_pct"),
        fetch("/history?limit=1"),
        fetch("/events/history?limit=30"),
      ]);
      if (mRes.ok) {
        const mData = await mRes.json();
        setLatestMetrics(mData.metrics || {});
      }
      if (latRes.ok) {
        const lData = await latRes.json();
        setLatencySeries(lData.series || []);
      }
      if (lossRes.ok) {
        const pData = await lossRes.json();
        setLossSeries(pData.series || []);
      }
      if (histRes.ok) {
        const hData = await histRes.json();
        const top = hData.scans?.[0];
        if (top) {
          const sRes = await fetch(`/scans/${top.id}`);
          if (sRes.ok) {
            setLatestScan(await sRes.json());
          }
        }
      }
      if (evRes.ok) {
        const eData = await evRes.json();
        setEvents(eData.events || []);
      }
    } catch {
      // Ignore transient network errors while backend is starting
    }
  }, []);

  useEffect(() => {
    refreshDashboard();
  }, [refreshDashboard]);

  // Auto-refresh via SSE (/events) with pause control
  useEffect(() => {
    if (paused) return undefined;

    const es = new EventSource("/events");
    es.addEventListener("status_change", (ev) => {
      const item = JSON.parse(ev.data);
      setEvents((prev) => {
        if (prev.some((e) => e.id && e.id === item.id)) return prev;
        return [item, ...prev].slice(0, 50);
      });
      refreshDashboard();
    });

    const timer = setInterval(refreshDashboard, 15000);
    return () => {
      es.close();
      clearInterval(timer);
    };
  }, [paused, refreshDashboard]);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1>netdiag</h1>
          <span>Network Connectivity Diagnostics</span>
        </div>

        <nav className="nav-tabs">
          <button
            className={`tab-btn ${tab === "diagnose" ? "active" : ""}`}
            onClick={() => setTab("diagnose")}
          >
            Diagnose
          </button>
          <button
            className={`tab-btn ${tab === "dashboard" ? "active" : ""}`}
            onClick={() => setTab("dashboard")}
          >
            Dashboard
          </button>
          <button
            className={`tab-btn ${tab === "history" ? "active" : ""}`}
            onClick={() => setTab("history")}
          >
            History
          </button>
        </nav>

        <div className="sse-controls">
          <span className={`dot ${paused ? "paused" : "live"}`} />
          <span>{paused ? "Updates paused" : "Live SSE"}</span>
          <button className="btn-secondary" onClick={() => setPaused((p) => !p)}>
            {paused ? "Resume" : "Pause"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
            title={`Current: ${theme} mode. Click to switch.`}
          >
            {theme === "dark" ? "🌙 Dark" : "☀️ Light"}
          </button>
        </div>
      </header>

      <main>
        {tab === "diagnose" && (
          <DiagnosePage
            onScanComplete={(report) => {
              setLatestScan(report);
              refreshDashboard();
            }}
          />
        )}
        {tab === "dashboard" && (
          <DashboardPage
            latestMetrics={latestMetrics}
            latencySeries={latencySeries}
            lossSeries={lossSeries}
            latestScan={latestScan}
            events={events}
          />
        )}
        {tab === "history" && <HistoryPage />}
      </main>
    </div>
  );
}
