"""Tests for CheckResult and DiagnosisReport models."""

from datetime import datetime, timezone

from netdiag.models import CheckResult, CheckStatus, DiagnosisReport


def test_check_result_defaults_and_serialization() -> None:
    res = CheckResult(
        name="gateway",
        status=CheckStatus.PASS,
        metrics={"latency_ms": 2.4, "packet_loss_pct": 0.0},
        message="Gateway 192.168.1.1 reachable",
        suggestion="",
        needs_root=False,
    )
    assert res.name == "gateway"
    assert res.status == CheckStatus.PASS
    assert isinstance(res.timestamp, datetime)
    assert res.timestamp.tzinfo == timezone.utc

    data = res.to_dict()
    assert data["name"] == "gateway"
    assert data["status"] == "PASS"
    assert data["metrics"]["latency_ms"] == 2.4
    assert data["needs_root"] is False
    assert "timestamp" in data


def test_diagnosis_report_serialization() -> None:
    r1 = CheckResult(name="interfaces", status=CheckStatus.PASS, message="eth0 up")
    r2 = CheckResult(
        name="gateway",
        status=CheckStatus.FAIL,
        message="Gateway unreachable",
        suggestion="Check router power",
    )
    report = DiagnosisReport(
        results=[r1, r2],
        likely_cause="Gateway unreachable",
        likely_cause_layer="gateway",
        suggested_next_steps=["Check router power"],
        exit_code=2,
    )
    data = report.to_dict()
    assert data["exit_code"] == 2
    assert data["likely_cause_layer"] == "gateway"
    assert len(data["results"]) == 2
    assert data["results"][1]["status"] == "FAIL"
