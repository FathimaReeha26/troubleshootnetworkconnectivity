"""Concurrent check runner and dependency-ordered diagnosis engine."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from netdiag.checks import ALL_CHECKS, CHECK_ORDER, BaseCheck, get_check
from netdiag.models import CheckResult, CheckStatus, DiagnosisReport
from netdiag.platform.base import PlatformAdapter, get_platform_adapter

DEFAULT_SCAN_CHECKS: tuple[str, ...] = (
    "interfaces",
    "gateway",
    "ip_reachability",
    "dns",
    "routing_mtu",
    "http",
    "proxy_vpn",
)


def build_diagnosis_report(results: list[CheckResult]) -> DiagnosisReport:
    """Order results by network-stack dependency and compute likely cause & exit code."""
    order_index = {name: idx for idx, name in enumerate(CHECK_ORDER)}
    ordered = sorted(results, key=lambda r: order_index.get(r.name, len(CHECK_ORDER)))

    first_fail = next((r for r in ordered if r.status == CheckStatus.FAIL), None)
    has_warn = any(r.status == CheckStatus.WARN for r in ordered)

    if first_fail is not None:
        exit_code = 2
        likely_layer = first_fail.name
        likely_cause = first_fail.message
    elif has_warn:
        exit_code = 1
        likely_layer = None
        likely_cause = None
    else:
        exit_code = 0
        likely_layer = None
        likely_cause = None

    suggestions: list[str] = []
    for r in ordered:
        if r.status in (CheckStatus.FAIL, CheckStatus.WARN) and r.suggestion:
            if r.suggestion not in suggestions:
                suggestions.append(r.suggestion)

    return DiagnosisReport(
        results=ordered,
        likely_cause=likely_cause,
        likely_cause_layer=likely_layer,
        suggested_next_steps=suggestions,
        exit_code=exit_code,
    )


class DiagnosticRunner:
    """Runs diagnostic checks concurrently and produces a DiagnosisReport."""

    def __init__(
        self,
        adapter: PlatformAdapter | None = None,
        checks: dict[str, BaseCheck] | None = None,
    ) -> None:
        self.adapter = adapter or get_platform_adapter()
        self.checks = checks or ALL_CHECKS

    def run_single(self, name: str, **kwargs: Any) -> CheckResult:
        """Run a single named check."""
        check = self.checks.get(name) or get_check(name)
        return check.execute(self.adapter, **kwargs)

    def run_all(
        self,
        include_traceroute: bool = False,
        on_result: Callable[[CheckResult], None] | None = None,
        check_kwargs: dict[str, dict[str, Any]] | None = None,
    ) -> DiagnosisReport:
        """Run all checks concurrently and assemble an ordered DiagnosisReport."""
        names = list(DEFAULT_SCAN_CHECKS)
        if include_traceroute:
            names.append("traceroute")

        selected = [self.checks[n] for n in names if n in self.checks]
        per_check_kwargs = check_kwargs or {}
        results: list[CheckResult] = []

        with ThreadPoolExecutor(max_workers=max(1, len(selected))) as pool:
            future_map = {
                pool.submit(
                    chk.execute,
                    self.adapter,
                    **per_check_kwargs.get(chk.name, {}),
                ): chk.name
                for chk in selected
            }
            for future in as_completed(future_map):
                name = future_map[future]
                try:
                    res = future.result()
                except Exception as exc:  # pragma: no cover - defensive guard
                    res = CheckResult(
                        name=name,
                        status=CheckStatus.FAIL,
                        message=f"Check '{name}' raised an unexpected error: {exc}",
                    )
                results.append(res)
                if on_result is not None:
                    on_result(res)

        return build_diagnosis_report(results)
