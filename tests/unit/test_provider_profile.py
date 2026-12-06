"""Tests for automatic NetworkProviderProfile builder."""

from datetime import UTC, datetime

from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.application.provider_profile import build_provider_profile
from isp_diagnostic.domain.models.diagnostic import TestResult
from isp_diagnostic.domain.models.enums import DiagnosticMode, RunStatus, TestStatus
from isp_diagnostic.domain.models.environment import EnvironmentInfo


def _session_with_isp(result: TestResult | None) -> DiagnosticSessionResult:
    now = datetime.now(UTC)
    return DiagnosticSessionResult(
        session_id="sess-isp",
        mode=DiagnosticMode.QUICK,
        started_at=now,
        finished_at=now,
        duration_ms=50.0,
        overall_status=RunStatus.COMPLETED,
        environment=EnvironmentInfo(
            platform="macos",
            os_version="macOS",
            architecture="arm64",
            app_version="0.1.0",
        ),
        discovery=None,
        results={"isp_and_cgnat": result} if result is not None else {},
        findings=(),
        warnings=(),
        skipped={},
        cancelled=False,
    )


def test_provider_profile_unavailable_when_skipped_or_missing() -> None:
    prof_none = build_provider_profile(_session_with_isp(None))
    assert prof_none.verification_status == "Unavailable"
    assert prof_none.confidence == "Low"

    prof_skip = build_provider_profile(
        _session_with_isp(
            TestResult(
                test_id="1",
                run_id="r",
                test_type="isp_and_cgnat",
                status=TestStatus.SKIPPED,
                error_message="Consent denied",
            )
        )
    )
    assert prof_skip.verification_status == "Unavailable"
    assert "Consent denied" in prof_skip.limitations[0]


def test_provider_profile_classifications_and_operator_distinction() -> None:
    broadband = build_provider_profile(
        _session_with_isp(
            TestResult(
                test_id="1",
                run_id="r",
                test_type="isp_and_cgnat",
                status=TestStatus.SUCCESS,
                normalized_data={
                    "public_ip": "103.10.20.30",
                    "ip_family": "ipv4",
                    "asn": 12345,
                    "asn_org": "Example Fiber Ltd",
                    "provider_name": "ipinfo",
                },
            )
        )
    )
    assert broadband.retail_isp is None
    assert broadband.network_operator == "Example Fiber Ltd"
    assert broadband.classification == "Broadband / Operator"
    assert broadband.verification_status == "Inferred"
    assert broadband.confidence == "Medium"

    vpn = build_provider_profile(
        _session_with_isp(
            TestResult(
                test_id="2",
                run_id="r",
                test_type="isp_and_cgnat",
                status=TestStatus.SUCCESS,
                normalized_data={
                    "public_ip": "198.51.100.1",
                    "asn_org": "Cloud Hosting VPN",
                },
            )
        )
    )
    assert vpn.classification == "VPN / Hosting"
