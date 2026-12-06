"""Tests for NetworkHealthAssessment and HistoricalComparison."""

from datetime import UTC, datetime

from isp_diagnostic.application.health_assessment import assess_network_health
from isp_diagnostic.application.history_comparison import compare_sessions
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.domain.models.diagnostic import TestResult
from isp_diagnostic.domain.models.enums import DiagnosticMode, RunStatus, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo


def _make_session(
    *,
    mode: DiagnosticMode = DiagnosticMode.QUICK,
    results: dict[str, TestResult] | None = None,
    skipped: dict[str, str] | None = None,
) -> DiagnosticSessionResult:
    now = datetime.now(UTC)
    return DiagnosticSessionResult(
        session_id="sess-test",
        mode=mode,
        started_at=now,
        finished_at=now,
        duration_ms=100.0,
        overall_status=RunStatus.COMPLETED,
        environment=EnvironmentInfo(
            platform="macos",
            os_version="macOS",
            architecture="arm64",
            app_version="0.1.0",
        ),
        discovery=None,
        results=results or {},
        findings=(),
        warnings=(),
        skipped=skipped or {},
        cancelled=False,
    )


def test_health_assessment_insufficient_evidence() -> None:
    session = _make_session(results={})
    assessment = assess_network_health(session)
    assert assessment.grade == "Insufficient Evidence"
    assert assessment.confidence == "Low"


def test_health_assessment_healthy_degraded_and_unreachable() -> None:
    healthy = _make_session(
        results={
            "gateway_reachability": TestResult(
                test_id="1",
                run_id="r",
                test_type="gateway_reachability",
                status=TestStatus.SUCCESS,
            ),
            "internet_connectivity": TestResult(
                test_id="2",
                run_id="r",
                test_type="internet_connectivity",
                status=TestStatus.SUCCESS,
            ),
            "dns_comparison": TestResult(
                test_id="3",
                run_id="r",
                test_type="dns_comparison",
                status=TestStatus.SUCCESS,
            ),
        }
    )
    assert assess_network_health(healthy).grade == "Healthy"
    assert assess_network_health(healthy).confidence == "High"

    degraded = _make_session(
        results={
            "gateway_reachability": TestResult(
                test_id="1",
                run_id="r",
                test_type="gateway_reachability",
                status=TestStatus.WARNING,
            ),
            "internet_connectivity": TestResult(
                test_id="2",
                run_id="r",
                test_type="internet_connectivity",
                status=TestStatus.SUCCESS,
            ),
        }
    )
    assert assess_network_health(degraded).grade == "Degraded"

    unreachable = _make_session(
        results={
            "gateway_reachability": TestResult(
                test_id="1",
                run_id="r",
                test_type="gateway_reachability",
                status=TestStatus.FAILED,
            ),
        }
    )
    assert assess_network_health(unreachable).grade == "Unreachable"


def test_historical_comparison_compatibility() -> None:
    s1 = _make_session(
        mode=DiagnosticMode.QUICK,
        results={
            "internet_connectivity": TestResult(
                test_id="1",
                run_id="r1",
                test_type="internet_connectivity",
                status=TestStatus.SUCCESS,
                normalized_data={"avg_latency_ms": 20.0},
            )
        },
    )
    s2 = _make_session(
        mode=DiagnosticMode.QUICK,
        results={
            "internet_connectivity": TestResult(
                test_id="2",
                run_id="r2",
                test_type="internet_connectivity",
                status=TestStatus.SUCCESS,
                normalized_data={"avg_latency_ms": 35.0},
            )
        },
    )
    s3 = _make_session(mode=DiagnosticMode.FULL, results=s2.results)

    comp = compare_sessions(s2, s1)
    assert comp.comparable is True
    assert "internet_connectivity.avg_latency_ms: 20.0 -> 35.0 (+15.0)" in comp.metric_deltas

    incompat = compare_sessions(s3, s1)
    assert incompat.comparable is False
