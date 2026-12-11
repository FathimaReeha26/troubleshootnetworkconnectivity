"""SQLite persistence layer for scans, check results, metrics, and status events."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Storage:
    """Thread-safe SQLite storage for netdiag."""

    def __init__(self, db_path: str | Path = "netdiag.db") -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS scans (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    exit_code INTEGER,
                    likely_cause_layer TEXT,
                    likely_cause TEXT,
                    suggested_next_steps TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS check_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    metrics TEXT NOT NULL,
                    message TEXT NOT NULL,
                    suggestion TEXT NOT NULL,
                    needs_root INTEGER NOT NULL,
                    duration_ms REAL NOT NULL,
                    raw_output TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    FOREIGN KEY (scan_id) REFERENCES scans(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    value REAL,
                    status TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_samples_metric_ts ON samples(metric, timestamp);

                CREATE TABLE IF NOT EXISTS status_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    component TEXT NOT NULL,
                    old_status TEXT,
                    new_status TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def create_scan(self, scan_id: str) -> dict[str, Any]:
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO scans (id, status, created_at)
                VALUES (?, 'running', ?)
                """,
                (scan_id, now),
            )
            self._conn.commit()
        return {"id": scan_id, "status": "running", "created_at": now}

    def save_check_result(self, scan_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO check_results (
                    scan_id, name, status, metrics, message, suggestion,
                    needs_root, duration_ms, raw_output, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scan_id,
                    result["name"],
                    result["status"],
                    json.dumps(result.get("metrics", {})),
                    result.get("message", ""),
                    result.get("suggestion", ""),
                    1 if result.get("needs_root") else 0,
                    float(result.get("duration_ms", 0.0)),
                    result.get("raw_output", ""),
                    result.get("timestamp", _utc_now_iso()),
                ),
            )
            self._conn.commit()

    def complete_scan(self, scan_id: str, report_dict: dict[str, Any]) -> None:
        now = _utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                UPDATE scans
                SET status = 'completed',
                    completed_at = ?,
                    exit_code = ?,
                    likely_cause_layer = ?,
                    likely_cause = ?,
                    suggested_next_steps = ?
                WHERE id = ?
                """,
                (
                    now,
                    report_dict.get("exit_code", 0),
                    report_dict.get("likely_cause_layer"),
                    report_dict.get("likely_cause"),
                    json.dumps(report_dict.get("suggested_next_steps", [])),
                    scan_id,
                ),
            )
            self._conn.commit()

    def get_scan(self, scan_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM scans WHERE id = ?", (scan_id,)).fetchone()
            if row is None:
                return None
            check_rows = self._conn.execute(
                "SELECT * FROM check_results WHERE scan_id = ? ORDER BY id ASC",
                (scan_id,),
            ).fetchall()

        results = [
            {
                "name": r["name"],
                "status": r["status"],
                "metrics": json.loads(r["metrics"]),
                "message": r["message"],
                "suggestion": r["suggestion"],
                "needs_root": bool(r["needs_root"]),
                "duration_ms": r["duration_ms"],
                "raw_output": r["raw_output"],
                "timestamp": r["timestamp"],
            }
            for r in check_rows
        ]
        return {
            "id": row["id"],
            "status": row["status"],
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
            "exit_code": row["exit_code"],
            "likely_cause_layer": row["likely_cause_layer"],
            "likely_cause": row["likely_cause"],
            "suggested_next_steps": json.loads(row["suggested_next_steps"]),
            "results": results,
        }

    def list_scans(self, limit: int = 50, status_filter: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM scans"
        params: list[Any] = []
        if status_filter:
            upper = status_filter.upper()
            if upper == "PASS":
                query += " WHERE exit_code = 0"
            elif upper == "WARN":
                query += " WHERE exit_code = 1"
            elif upper == "FAIL":
                query += " WHERE exit_code = 2"
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [
            {
                "id": r["id"],
                "status": r["status"],
                "created_at": r["created_at"],
                "completed_at": r["completed_at"],
                "exit_code": r["exit_code"],
                "likely_cause_layer": r["likely_cause_layer"],
                "likely_cause": r["likely_cause"],
                "suggested_next_steps": json.loads(r["suggested_next_steps"]),
            }
            for r in rows
        ]

    # Sample & status event helpers (used in Phase 3)
    def insert_sample(
        self,
        metric: str,
        value: float | None,
        status: str,
        timestamp: datetime | None = None,
    ) -> None:
        ts = (timestamp or datetime.now(timezone.utc)).isoformat()
        with self._lock:
            self._conn.execute(
                "INSERT INTO samples (timestamp, metric, value, status) VALUES (?, ?, ?, ?)",
                (ts, metric, value, status),
            )
            self._conn.commit()

    def prune_samples(self, retention_days: int = 7, now: datetime | None = None) -> int:
        ref = now or datetime.now(timezone.utc)
        cutoff = (ref - timedelta(days=retention_days)).isoformat()
        with self._lock:
            cur = self._conn.execute("DELETE FROM samples WHERE timestamp < ?", (cutoff,))
            self._conn.commit()
            return cur.rowcount

    def get_latest_metrics(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.metric, s.value, s.status, s.timestamp
                FROM samples s
                INNER JOIN (
                    SELECT metric, MAX(id) AS max_id
                    FROM samples
                    GROUP BY metric
                ) latest ON s.id = latest.max_id
                """
            ).fetchall()
        return {
            r["metric"]: {
                "metric": r["metric"],
                "value": r["value"],
                "status": r["status"],
                "timestamp": r["timestamp"],
            }
            for r in rows
        }

    def get_metric_series(
        self,
        metric: str,
        since: datetime | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        params: list[Any] = [metric]
        sql = "SELECT timestamp, metric, value, status FROM samples WHERE metric = ?"
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since.isoformat())
        sql += " ORDER BY timestamp ASC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [
            {
                "timestamp": r["timestamp"],
                "metric": r["metric"],
                "value": r["value"],
                "status": r["status"],
            }
            for r in rows
        ]

    def record_status_event(
        self,
        component: str,
        old_status: str | None,
        new_status: str,
        message: str,
        timestamp: datetime | None = None,
    ) -> dict[str, Any]:
        ts = (timestamp or datetime.now(timezone.utc)).isoformat()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO status_events (timestamp, component, old_status, new_status, message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (ts, component, old_status, new_status, message),
            )
            self._conn.commit()
            event_id = cur.lastrowid
        return {
            "id": event_id,
            "timestamp": ts,
            "component": component,
            "old_status": old_status,
            "new_status": new_status,
            "message": message,
        }

    def list_status_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM status_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": r["id"],
                "timestamp": r["timestamp"],
                "component": r["component"],
                "old_status": r["old_status"],
                "new_status": r["new_status"],
                "message": r["message"],
            }
            for r in rows
        ]
