"""Per-test live execution registry and accurate status counters."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from isp_diagnostic.domain.models.enums import TestStatus

_TERMINAL_STATUSES = {
    TestStatus.SUCCESS.value,
    TestStatus.WARNING.value,
    TestStatus.FAILED.value,
    TestStatus.SKIPPED.value,
    TestStatus.CANCELLED.value,
    TestStatus.INCONCLUSIVE.value,
    TestStatus.UNSUPPORTED.value,
}


@dataclass
class ExecutionRecord:
    """Mutable per-test execution record."""

    test_id: str
    name: str
    status: str = "pending"
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_s: float | None = None
    has_result: bool = False
    summary: str = ""
    error: str | None = None


@dataclass(frozen=True)
class ExecutionCounters:
    """Accurate counters derived from ExecutionTracker records."""

    total: int
    completed: int
    passed: int
    warning: int
    failed: int
    skipped: int
    cancelled: int
    inconclusive: int
    remaining: int


class ExecutionTracker:
    """Tracks per-test execution state and counters for a diagnostic session."""

    def __init__(self, plan: Sequence[str] = ()) -> None:
        self._records: dict[str, ExecutionRecord] = {
            test_id: ExecutionRecord(
                test_id=test_id,
                name=test_id.replace("_", " ").title(),
            )
            for test_id in plan
        }

    def ensure_test(self, test_id: str) -> ExecutionRecord:
        if test_id not in self._records:
            self._records[test_id] = ExecutionRecord(
                test_id=test_id,
                name=test_id.replace("_", " ").title(),
            )
        return self._records[test_id]

    def mark_running(self, test_id: str, timestamp: datetime) -> None:
        rec = self.ensure_test(test_id)
        rec.status = "running"
        rec.started_at = timestamp

    def mark_completed(
        self,
        test_id: str,
        *,
        status: TestStatus,
        timestamp: datetime,
        duration_s: float | None = None,
        has_result: bool = False,
        summary: str = "",
        error: str | None = None,
    ) -> None:
        rec = self.ensure_test(test_id)
        rec.status = status.value
        rec.completed_at = timestamp
        if duration_s is not None:
            rec.duration_s = round(duration_s, 2)
        elif rec.started_at is not None:
            rec.duration_s = round(max(0.0, (timestamp - rec.started_at).total_seconds()), 2)
        rec.has_result = has_result
        rec.summary = summary
        rec.error = error

    def records(self) -> tuple[ExecutionRecord, ...]:
        return tuple(self._records.values())

    def counters(self) -> ExecutionCounters:
        total = len(self._records)
        passed = sum(1 for r in self._records.values() if r.status == TestStatus.SUCCESS.value)
        warning = sum(1 for r in self._records.values() if r.status == TestStatus.WARNING.value)
        failed = sum(1 for r in self._records.values() if r.status == TestStatus.FAILED.value)
        skipped = sum(1 for r in self._records.values() if r.status == TestStatus.SKIPPED.value)
        cancelled = sum(1 for r in self._records.values() if r.status == TestStatus.CANCELLED.value)
        inconclusive = sum(
            1
            for r in self._records.values()
            if r.status in {TestStatus.INCONCLUSIVE.value, TestStatus.UNSUPPORTED.value}
        )
        completed = sum(1 for r in self._records.values() if r.status in _TERMINAL_STATUSES)
        remaining = max(0, total - completed)
        return ExecutionCounters(
            total=total,
            completed=completed,
            passed=passed,
            warning=warning,
            failed=failed,
            skipped=skipped,
            cancelled=cancelled,
            inconclusive=inconclusive,
            remaining=remaining,
        )
