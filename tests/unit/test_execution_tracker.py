"""Acceptance tests for ExecutionTracker per-test registry and counters."""

from datetime import UTC, datetime, timedelta

from isp_diagnostic.application.execution_tracker import ExecutionTracker
from isp_diagnostic.domain.models.enums import TestStatus


def test_execution_tracker_lifecycle_and_accurate_counters() -> None:
    t0 = datetime(2026, 12, 6, 0, 0, 0, tzinfo=UTC)
    tracker = ExecutionTracker(
        plan=(
            "network_discovery",
            "gateway_reachability",
            "internet_connectivity",
            "dns_comparison",
            "isp_and_cgnat",
            "throughput",
        )
    )

    c0 = tracker.counters()
    assert c0.total == 6
    assert c0.completed == 0
    assert c0.remaining == 6

    tracker.mark_running("network_discovery", t0)
    tracker.mark_completed(
        "network_discovery",
        status=TestStatus.SUCCESS,
        timestamp=t0 + timedelta(seconds=1.5),
        has_result=True,
        summary="Network discovery complete",
    )
    tracker.mark_completed(
        "gateway_reachability",
        status=TestStatus.WARNING,
        timestamp=t0 + timedelta(seconds=2.0),
        has_result=True,
        summary="High jitter",
    )
    tracker.mark_completed(
        "internet_connectivity",
        status=TestStatus.FAILED,
        timestamp=t0 + timedelta(seconds=3.0),
        has_result=False,
        summary="Failed internet_connectivity",
        error="timeout",
    )
    tracker.mark_completed(
        "dns_comparison",
        status=TestStatus.SKIPPED,
        timestamp=t0 + timedelta(seconds=3.1),
        has_result=False,
        summary="Skipped dns_comparison",
    )
    tracker.mark_completed(
        "isp_and_cgnat",
        status=TestStatus.INCONCLUSIVE,
        timestamp=t0 + timedelta(seconds=3.2),
        has_result=False,
        summary="Inconclusive",
    )
    tracker.mark_completed(
        "throughput",
        status=TestStatus.CANCELLED,
        timestamp=t0 + timedelta(seconds=3.3),
        has_result=False,
        summary="Cancelled",
    )

    c = tracker.counters()
    assert c.total == 6
    assert c.completed == 6
    assert c.passed == 1
    assert c.warning == 1
    assert c.failed == 1
    assert c.skipped == 1
    assert c.inconclusive == 1
    assert c.cancelled == 1
    assert c.remaining == 0

    recs = {r.test_id: r for r in tracker.records()}
    assert recs["network_discovery"].duration_s == 1.5
    assert recs["internet_connectivity"].error == "timeout"


def test_execution_tracker_empty_and_all_inconclusive() -> None:
    empty = ExecutionTracker(plan=())
    ec = empty.counters()
    assert ec.total == 0
    assert ec.completed == 0
    assert ec.remaining == 0

    t0 = datetime(2026, 12, 6, 0, 0, 0, tzinfo=UTC)
    inc = ExecutionTracker(plan=("a", "b", "c"))
    for idx, name in enumerate(("a", "b", "c"), start=1):
        inc.mark_completed(
            name,
            status=TestStatus.INCONCLUSIVE,
            timestamp=t0 + timedelta(seconds=idx),
            has_result=False,
            summary="Inconclusive",
        )
    ic = inc.counters()
    assert ic.total == 3
    assert ic.completed == 3
    assert ic.passed == 0
    assert ic.inconclusive == 3
    assert ic.remaining == 0
