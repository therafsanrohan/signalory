"""Unit tests for evidence-based English and Bangla ISP complaint generation."""

from datetime import UTC, datetime

from isp_diagnostic.application.complaints import (
    ComplaintUserDetails,
    generate_isp_complaint,
)
from isp_diagnostic.application.findings import FindingRecord
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.domain.models.diagnostic import Measurement, TestResult
from isp_diagnostic.domain.models.enums import (
    Confidence,
    DiagnosticMode,
    PlatformType,
    RunStatus,
    Severity,
    TestStatus,
)
from isp_diagnostic.domain.models.environment import EnvironmentInfo


def _session_with_findings() -> DiagnosticSessionResult:
    now = datetime(2026, 12, 6, 14, 0, 0, tzinfo=UTC)
    env = EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )
    results = {
        "internet_connectivity": TestResult(
            test_id="inet-1",
            run_id="s1",
            test_type="internet_connectivity",
            status=TestStatus.WARNING,
            measurements=[
                Measurement(
                    name="icmp_probe_loss:1.1.1.1",
                    value=20.0,
                    unit="%",
                    sample_count=10,
                    method="icmp_probe_response_loss",
                    timestamp=now,
                )
            ],
        ),
        "gateway_reachability": TestResult(
            test_id="gw-1",
            run_id="s1",
            test_type="gateway_reachability",
            status=TestStatus.INCONCLUSIVE,
            error_message="0 ICMP replies",
        ),
    }
    findings = (
        FindingRecord(
            finding_id="internet_partial_or_icmp_filtered",
            title="Partial target failure or ICMP filtering",
            explanation="20% probe loss observed.",
            severity=Severity.LOW,
            confidence=Confidence.MEDIUM,
            supporting_evidence=("test:inet-1:warning",),
            contradictory_evidence=(),
            recommended_action="Inspect target details.",
            limitations=("ICMP probe-response loss is not definitive application packet loss.",),
            related_diagnostics=("internet_connectivity",),
        ),
    )
    return DiagnosticSessionResult(
        session_id="s1",
        mode=DiagnosticMode.QUICK,
        started_at=now,
        finished_at=now,
        duration_ms=500.0,
        overall_status=RunStatus.COMPLETED_WITH_WARNINGS,
        environment=env,
        discovery=None,
        results=results,
        findings=findings,
        warnings=(),
        skipped={},
        cancelled=False,
    )


def test_generate_complaint_english_and_bangla() -> None:
    session = _session_with_findings()
    details = ComplaintUserDetails(
        isp_name="Example ISP",
        customer_name="Rafsan",
        account_reference="ACC-42",
        additional_notes="Frequent drops at night",
    )

    en = generate_isp_complaint(session, language="en", user_details=details)
    assert en.language == "en"
    assert en.has_actionable_evidence is True
    assert "suspected_packet_loss" in en.categories
    assert "Direct Measurements:" in en.body
    assert "Diagnostic Interpretations / Suspected Causes:" in en.body
    assert "Inconclusive or Skipped Observations:" in en.body
    assert "20.0 %" in en.body
    assert "Example ISP" in en.body
    assert "ACC-42" in en.body

    bn = generate_isp_complaint(session, language="bn", user_details=details)
    assert bn.language == "bn"
    assert bn.has_actionable_evidence is True
    assert "প্রিয় Example ISP" in bn.body
    assert "সরাসরি পরিমাপকৃত তথ্য" in bn.body
    assert "20.0 %" in bn.body


def test_generate_complaint_empty_or_insufficient_session() -> None:
    now = datetime(2026, 12, 6, 14, 0, 0, tzinfo=UTC)
    empty = DiagnosticSessionResult(
        session_id="s-empty",
        mode=DiagnosticMode.QUICK,
        started_at=now,
        finished_at=now,
        duration_ms=10.0,
        overall_status=RunStatus.PARTIAL,
        environment=EnvironmentInfo(
            platform=PlatformType.MACOS,
            os_version="macOS-15.0",
            architecture="arm64",
            app_version="0.1.0",
        ),
        discovery=None,
        results={},
        findings=(),
        warnings=(),
        skipped={},
        cancelled=False,
    )
    res = generate_isp_complaint(empty, language="en")
    assert res.has_actionable_evidence is False
    assert "insufficient actionable measurements" in res.body.lower()
