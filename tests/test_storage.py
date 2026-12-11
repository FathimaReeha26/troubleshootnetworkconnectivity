"""Unit tests for SQLite Storage."""

from pathlib import Path

from netdiag.storage import Storage


def test_storage_scan_lifecycle_and_history_filter(tmp_path: Path) -> None:
    db = Storage(tmp_path / "test.db")
    try:
        db.create_scan("scan-1")
        db.save_check_result(
            "scan-1",
            {
                "name": "interfaces",
                "status": "PASS",
                "metrics": {"active_non_loopback_count": 1},
                "message": "eth0 up",
                "suggestion": "",
                "needs_root": False,
                "duration_ms": 5.0,
                "raw_output": "",
            },
        )
        db.complete_scan(
            "scan-1",
            {
                "exit_code": 0,
                "likely_cause_layer": None,
                "likely_cause": None,
                "suggested_next_steps": [],
            },
        )

        db.create_scan("scan-2")
        db.complete_scan(
            "scan-2",
            {
                "exit_code": 2,
                "likely_cause_layer": "dns",
                "likely_cause": "DNS failed",
                "suggested_next_steps": ["Switch to 1.1.1.1"],
            },
        )

        scan1 = db.get_scan("scan-1")
        assert scan1 is not None
        assert scan1["status"] == "completed"
        assert len(scan1["results"]) == 1
        assert scan1["results"][0]["name"] == "interfaces"

        all_scans = db.list_scans()
        assert len(all_scans) == 2

        failed_only = db.list_scans(status_filter="FAIL")
        assert len(failed_only) == 1
        assert failed_only[0]["id"] == "scan-2"
    finally:
        db.close()
