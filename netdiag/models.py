"""Result models for netdiag diagnostic checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class CheckStatus(str, Enum):
    """Outcome status of a diagnostic check."""

    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"


@dataclass
class CheckResult:
    """Structured result returned by every diagnostic check."""

    name: str
    status: CheckStatus
    metrics: dict[str, Any] = field(default_factory=dict)
    message: str = ""
    suggestion: str = ""
    needs_root: bool = False
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: float = 0.0
    raw_output: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the check result into a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "status": self.status.value,
            "metrics": self.metrics,
            "message": self.message,
            "suggestion": self.suggestion,
            "needs_root": self.needs_root,
            "timestamp": self.timestamp.isoformat(),
            "duration_ms": round(self.duration_ms, 2),
            "raw_output": self.raw_output,
        }


@dataclass
class DiagnosisReport:
    """Aggregated diagnosis report across ordered network-stack checks."""

    results: list[CheckResult]
    likely_cause: str | None = None
    likely_cause_layer: str | None = None
    suggested_next_steps: list[str] = field(default_factory=list)
    exit_code: int = 0
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full diagnosis report into a JSON-compatible dictionary."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "exit_code": self.exit_code,
            "likely_cause_layer": self.likely_cause_layer,
            "likely_cause": self.likely_cause,
            "suggested_next_steps": self.suggested_next_steps,
            "results": [r.to_dict() for r in self.results],
        }
