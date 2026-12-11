"""Unit tests for DiagnosticRunner and diagnosis ordering."""

from typing import Any
from unittest.mock import MagicMock

from netdiag.checks.base import BaseCheck
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter
from netdiag.runner import DiagnosticRunner, build_diagnosis_report


class _StubCheck(BaseCheck):
    def __init__(self, name: str, status: CheckStatus, message: str, suggestion: str = "") -> None:
        self.name = name
        self._status = status
        self._message = message
        self._suggestion = suggestion

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        return CheckResult(
            name=self.name,
            status=self._status,
            message=self._message,
            suggestion=self._suggestion,
        )


def test_build_report_picks_first_fail_in_dependency_order() -> None:
    # Even if http is passed first, gateway is earlier in the stack so it wins.
    http_fail = CheckResult(name="http", status=CheckStatus.FAIL, message="HTTP failed", suggestion="Fix HTTP")
    gw_fail = CheckResult(name="gateway", status=CheckStatus.FAIL, message="Gateway down", suggestion="Reboot router")
    iface_pass = CheckResult(name="interfaces", status=CheckStatus.PASS, message="eth0 up")

    report = build_diagnosis_report([http_fail, gw_fail, iface_pass])
    assert [r.name for r in report.results] == ["interfaces", "gateway", "http"]
    assert report.likely_cause_layer == "gateway"
    assert report.likely_cause == "Gateway down"
    assert report.exit_code == 2
    assert report.suggested_next_steps == ["Reboot router", "Fix HTTP"]


def test_build_report_warn_and_pass_exit_codes() -> None:
    warn_report = build_diagnosis_report(
        [
            CheckResult(name="interfaces", status=CheckStatus.PASS),
            CheckResult(name="proxy_vpn", status=CheckStatus.WARN, message="VPN active", suggestion="Check VPN"),
        ]
    )
    assert warn_report.exit_code == 1
    assert warn_report.likely_cause is None

    pass_report = build_diagnosis_report(
        [
            CheckResult(name="interfaces", status=CheckStatus.PASS),
            CheckResult(name="traceroute", status=CheckStatus.SKIPPED),
        ]
    )
    assert pass_report.exit_code == 0


def test_runner_executes_concurrently_and_streams_callbacks() -> None:
    checks = {
        "interfaces": _StubCheck("interfaces", CheckStatus.PASS, "eth0 up"),
        "gateway": _StubCheck("gateway", CheckStatus.PASS, "gw ok"),
        "ip_reachability": _StubCheck("ip_reachability", CheckStatus.PASS, "ips ok"),
        "dns": _StubCheck("dns", CheckStatus.FAIL, "DNS failed", "Switch to 1.1.1.1"),
    }
    seen: list[str] = []
    runner = DiagnosticRunner(adapter=MagicMock(), checks=checks)
    report = runner.run_all(on_result=lambda r: seen.append(r.name))

    assert len(seen) == 4
    assert report.likely_cause_layer == "dns"
    assert report.exit_code == 2
