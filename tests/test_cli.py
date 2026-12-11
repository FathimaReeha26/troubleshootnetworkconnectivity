"""Unit tests for the netdiag CLI."""

from __future__ import annotations

import io
import json
from typing import Any
from unittest.mock import MagicMock, patch

from rich.console import Console

from netdiag.checks.base import BaseCheck
from netdiag.cli import main
from netdiag.models import CheckResult, CheckStatus
from netdiag.platform.base import PlatformAdapter
from netdiag.runner import DiagnosticRunner


class _FakeCheck(BaseCheck):
    def __init__(self, name: str, status: CheckStatus, message: str, suggestion: str = "", raw: str = "") -> None:
        self.name = name
        self._status = status
        self._message = message
        self._suggestion = suggestion
        self._raw = raw

    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        return CheckResult(
            name=self.name,
            status=self._status,
            metrics={"target": kwargs.get("url") or kwargs.get("host")},
            message=self._message,
            suggestion=self._suggestion,
            raw_output=self._raw,
        )


def _make_runner(status_map: dict[str, CheckStatus] | None = None) -> DiagnosticRunner:
    statuses = status_map or {}
    checks = {
        name: _FakeCheck(
            name=name,
            status=statuses.get(name, CheckStatus.PASS),
            message=f"{name} {statuses.get(name, CheckStatus.PASS).value}",
            suggestion=f"fix {name}" if statuses.get(name, CheckStatus.PASS) != CheckStatus.PASS else "",
            raw=f"raw output for {name}",
        )
        for name in (
            "interfaces",
            "gateway",
            "ip_reachability",
            "dns",
            "routing_mtu",
            "http",
            "proxy_vpn",
            "traceroute",
        )
    }
    return DiagnosticRunner(adapter=MagicMock(), checks=checks)


def test_cli_full_scan_pass_json(capsys: Any) -> None:
    runner = _make_runner()
    code = main(["--json"], runner=runner)
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["exit_code"] == 0
    assert payload["likely_cause"] is None
    assert len(payload["results"]) == 7


def test_cli_full_scan_warn_and_fail_exit_codes() -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False)

    warn_runner = _make_runner({"proxy_vpn": CheckStatus.WARN})
    assert main([], runner=warn_runner, console=console) == 1

    fail_runner = _make_runner({"dns": CheckStatus.FAIL, "http": CheckStatus.FAIL})
    assert main(["--verbose"], runner=fail_runner, console=console) == 2
    output = buf.getvalue()
    assert "Likely cause" in output
    assert "dns" in output
    assert "raw output for dns" in output


def test_cli_check_single_with_target(capsys: Any) -> None:
    runner = _make_runner()
    code = main(["check", "http", "https://example.org", "--json"], runner=runner)
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "http"
    assert payload["metrics"]["target"] == "https://example.org"


def test_cli_trace_command(capsys: Any) -> None:
    runner = _make_runner()
    code = main(["trace", "8.8.8.8", "--json"], runner=runner)
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "traceroute"
    assert payload["metrics"]["target"] == "8.8.8.8"


def test_cli_fix_asks_confirmation_and_aborts_on_no() -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False)
    runner = _make_runner({"dns": CheckStatus.FAIL})

    with patch("netdiag.cli.run_command") as mock_cmd:
        code = main(["fix", "dns"], runner=runner, console=console, input_fn=lambda _: "n")

    assert code == 2
    mock_cmd.assert_not_called()
    assert "Aborted" in buf.getvalue()


def test_cli_fix_executes_only_after_confirmation() -> None:
    buf = io.StringIO()
    console = Console(file=buf, force_terminal=False)
    runner = _make_runner({"dns": CheckStatus.FAIL})

    with patch("netdiag.cli.run_command") as mock_cmd:
        mock_cmd.return_value = MagicMock(returncode=0, stdout="Flushed", combined="Flushed")
        code = main(["fix", "dns"], runner=runner, console=console, input_fn=lambda _: "y")

    assert code == 0
    mock_cmd.assert_called_once()
