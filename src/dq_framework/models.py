"""Shared result/report data structures used across the framework."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """How serious a failing check is.

    CRITICAL failures are meant to gate a pipeline (non-zero exit code).
    WARNING failures are surfaced but do not block by default.
    INFO is purely observational (e.g. informational drift notices).
    """

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        return {"info": 0, "warning": 1, "critical": 2}[self.value]


@dataclass
class CheckResult:
    """The structured outcome of running a single DataQualityCheck."""

    check_name: str
    check_type: str
    column: str | None
    severity: Severity
    passed: bool
    total_rows: int
    failed_rows: int
    message: str
    examples: list[dict[str, Any]] = field(default_factory=list)

    @property
    def failure_rate(self) -> float:
        if self.total_rows == 0:
            return 0.0
        return round(self.failed_rows / self.total_rows, 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_name": self.check_name,
            "check_type": self.check_type,
            "column": self.column,
            "severity": self.severity.value,
            "passed": self.passed,
            "total_rows": self.total_rows,
            "failed_rows": self.failed_rows,
            "failure_rate": self.failure_rate,
            "message": self.message,
            "examples": self.examples,
        }


@dataclass
class DatasetReport:
    """Aggregated report for all checks run against a single dataset."""

    dataset: str
    source: str
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    row_count: int = 0
    column_count: int = 0
    results: list[CheckResult] = field(default_factory=list)

    @property
    def total_checks(self) -> int:
        return len(self.results)

    @property
    def passed_checks(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def failed_checks(self) -> int:
        return sum(1 for r in self.results if not r.passed)

    def failures_by_severity(self, severity: Severity) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and r.severity == severity]

    @property
    def critical_failures(self) -> list[CheckResult]:
        return self.failures_by_severity(Severity.CRITICAL)

    @property
    def warning_failures(self) -> list[CheckResult]:
        return self.failures_by_severity(Severity.WARNING)

    @property
    def info_failures(self) -> list[CheckResult]:
        return self.failures_by_severity(Severity.INFO)

    @property
    def passed(self) -> bool:
        """A dataset "passes" overall if it has no critical failures."""
        return len(self.critical_failures) == 0

    def exit_code(self) -> int:
        """CI/pipeline-gating exit code.

        0 -> everything passed
        1 -> only warning/info-level failures (non-blocking)
        2 -> at least one critical failure (should block the pipeline)
        """
        if self.critical_failures:
            return 2
        if self.warning_failures or self.info_failures:
            return 1
        return 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "source": self.source,
            "generated_at": self.generated_at,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "summary": {
                "total_checks": self.total_checks,
                "passed_checks": self.passed_checks,
                "failed_checks": self.failed_checks,
                "critical_failures": len(self.critical_failures),
                "warning_failures": len(self.warning_failures),
                "info_failures": len(self.info_failures),
                "overall_passed": self.passed,
                "exit_code": self.exit_code(),
            },
            "results": [r.to_dict() for r in self.results],
        }
