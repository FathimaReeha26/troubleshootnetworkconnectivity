"""Live network integration tests (automatically skipped when offline)."""

import pytest

from netdiag.models import CheckStatus
from netdiag.runner import DiagnosticRunner


@pytest.mark.integration
def test_live_full_scan() -> None:
    runner = DiagnosticRunner()
    report = runner.run_all()
    assert len(report.results) == 7
    assert report.exit_code in (0, 1, 2)
    by_name = {r.name: r for r in report.results}
    assert by_name["interfaces"].status == CheckStatus.PASS
    assert by_name["dns"].status in (CheckStatus.PASS, CheckStatus.WARN)
