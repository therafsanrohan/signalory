"""Deterministic tests for Orchestrator, FindingsEngine, and Phase 03.7 audit."""

import ast
from pathlib import Path

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.application.findings import FindingsEngine
from isp_diagnostic.application.orchestrator import DiagnosticOrchestrator, ProgressEvent
from isp_diagnostic.diagnostics.bufferbloat import (
    BufferbloatClassification,
    PhaseLatencyResult,
    analyze_bufferbloat,
)
from isp_diagnostic.domain.models.diagnostic import ConsentFlags, TestResult
from isp_diagnostic.domain.models.enums import (
    Confidence,
    DiagnosticMode,
    PlatformType,
    RunStatus,
    Severity,
    TestStatus,
)
from isp_diagnostic.domain.models.environment import (
    EnvironmentInfo,
    NetworkDiscoveryResult,
)
from isp_diagnostic.domain.protocols import CancellationToken, ProcessExecutionResult
from isp_diagnostic.platforms.macos.adapter import MacOSPlatformAdapter


def _dummy_env() -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )


def test_audit_regression_bufferbloat_zero_bytes_load_is_inconclusive() -> None:
    idle = PhaseLatencyResult(
        phase="idle",
        target="1.1.1.1",
        rtts_ms=(10.0, 10.0, 10.0),
        valid_sample_count=3,
        median_ms=10.0,
        p95_ms=10.0,
        jitter_ms=0.0,
    )
    dl_zero = PhaseLatencyResult(
        phase="download_load",
        target="1.1.1.1",
        rtts_ms=(11.0, 11.0, 11.0),
        valid_sample_count=3,
        median_ms=11.0,
        p95_ms=11.0,
        jitter_ms=0.0,
        bytes_transferred=0,
    )
    ul_zero = PhaseLatencyResult(
        phase="upload_load",
        target="1.1.1.1",
        rtts_ms=(11.0, 11.0, 11.0),
        valid_sample_count=3,
        median_ms=11.0,
        p95_ms=11.0,
        jitter_ms=0.0,
        bytes_transferred=0,
    )
    res = analyze_bufferbloat(
        target="1.1.1.1",
        target_type="external_icmp",
        idle=idle,
        download_load=dl_zero,
        upload_load=ul_zero,
    )
    assert res.classification == BufferbloatClassification.INCONCLUSIVE
    assert res.reliable is False


def test_application_layer_has_no_ui_imports() -> None:
    app_root = Path(__file__).resolve().parents[2] / "src" / "isp_diagnostic" / "application"
    for py_file in app_root.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(("PySide6", "isp_diagnostic.ui"))
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(("PySide6", "isp_diagnostic.ui"))


def test_findings_engine_all_major_scenarios() -> None:
    engine = FindingsEngine()
    results = {
        "gateway_reachability": TestResult(
            test_id="gw-1",
            run_id="r1",
            test_type="gateway_reachability",
            status=TestStatus.INCONCLUSIVE,
        ),
        "internet_connectivity": TestResult(
            test_id="inet-1",
            run_id="r1",
            test_type="internet_connectivity",
            status=TestStatus.SUCCESS,
        ),
        "dns_comparison": TestResult(
            test_id="dns-1",
            run_id="r1",
            test_type="dns_comparison",
            status=TestStatus.WARNING,
            normalized_data={
                "resolver_summaries": [
                    {"resolver_id": "system", "failure_count": 2, "success_count": 0},
                    {"resolver_id": "1.1.1.1", "failure_count": 0, "success_count": 2},
                ]
            },
        ),
        "traceroute": TestResult(
            test_id="tr-1",
            run_id="r1",
            test_type="traceroute",
            status=TestStatus.WARNING,
            normalized_data={
                "analysis": {
                    "destination_reached": False,
                    "intermediate_timeouts_present": True,
                }
            },
        ),
        "isp_and_cgnat": TestResult(
            test_id="isp-1",
            run_id="r1",
            test_type="isp_and_cgnat",
            status=TestStatus.SUCCESS,
            normalized_data={
                "cgnat": {
                    "classification": "confirmed",
                    "evidence": ["WAN in 100.64.0.0/10 differs from public IP."],
                    "limitations": ["IPv4 only."],
                }
            },
        ),
        "throughput": TestResult(
            test_id="tp-1",
            run_id="r1",
            test_type="throughput",
            status=TestStatus.SUCCESS,
            normalized_data={"download": {"mbps": 2.5}},
        ),
        "bufferbloat": TestResult(
            test_id="bb-1",
            run_id="r1",
            test_type="bufferbloat",
            status=TestStatus.WARNING,
            normalized_data={
                "idle": {"median_ms": 90.0},
                "download_increase_ms": 60.0,
                "upload_increase_ms": 120.0,
                "limitations": ["Signalory thresholds."],
            },
        ),
    }

    findings = engine.analyze(results=results)
    ids = {f.finding_id for f in findings}
    assert "gateway_no_icmp_response" in ids
    assert "dns_system_resolver_issues" in ids
    assert "traceroute_destination_not_reached" in ids
    assert "traceroute_intermediate_timeouts" in ids
    assert "cgnat_detected_or_likely" in ids
    assert "low_measured_throughput" in ids
    assert "high_idle_latency" in ids
    assert "high_download_bufferbloat" in ids
    assert "high_upload_bufferbloat" in ids

    gw_finding = next(f for f in findings if f.finding_id == "gateway_no_icmp_response")
    assert gw_finding.contradictory_evidence == ("test:inet-1:internet_reachable",)
    assert gw_finding.severity == Severity.LOW


def test_findings_engine_insufficient_evidence() -> None:
    engine = FindingsEngine()
    findings = engine.analyze(
        results={
            "isp_and_cgnat": TestResult(
                test_id="isp-1",
                run_id="r1",
                test_type="isp_and_cgnat",
                status=TestStatus.SKIPPED,
            )
        }
    )
    assert len(findings) == 1
    assert findings[0].finding_id == "insufficient_diagnostic_evidence"
    assert findings[0].confidence == Confidence.LOW


class _MockAdapter(MacOSPlatformAdapter):
    def discover_network(
        self, cancel_token: CancellationToken | None = None
    ) -> NetworkDiscoveryResult:
        del cancel_token
        return NetworkDiscoveryResult(
            status=TestStatus.INCONCLUSIVE,
            discovery_method="mock",
        )


class _MockRunner:
    def run(
        self,
        args: object,
        *,
        timeout_seconds: float,
        max_output_bytes: int = 1_048_576,
        cancel_token: CancellationToken | None = None,
    ) -> ProcessExecutionResult:
        del args, timeout_seconds, max_output_bytes, cancel_token
        return ProcessExecutionResult(command=("ping",), exit_code=0, stdout="", stderr="")


def test_orchestrator_selected_tests_consent_and_progress() -> None:
    events: list[ProgressEvent] = []
    orch = DiagnosticOrchestrator(
        adapter=_MockAdapter(runner=_MockRunner()),
        runner=_MockRunner(),
    )
    session = orch.run_session(
        mode=DiagnosticMode.QUICK,
        consent_flags=ConsentFlags(external_ip_lookup=False, throughput_test=False),
        selected_tests=("network_discovery", "gateway_reachability", "isp_and_cgnat", "throughput"),
        on_progress=events.append,
        environment=_dummy_env(),
    )
    assert session.cancelled is False
    assert [e.diagnostic_id for e in events if e.is_running] == [
        "network_discovery",
        "gateway_reachability",
        "isp_and_cgnat",
        "throughput",
    ]
    assert [e.diagnostic_id for e in events if not e.is_running] == [
        "network_discovery",
        "gateway_reachability",
        "isp_and_cgnat",
        "throughput",
    ]
    assert session.results["gateway_reachability"].status == TestStatus.INCONCLUSIVE
    assert session.results["isp_and_cgnat"].status == TestStatus.SKIPPED
    assert session.results["throughput"].status == TestStatus.SKIPPED
    assert "isp_and_cgnat" in session.skipped
    assert session.overall_status == RunStatus.COMPLETED_WITH_WARNINGS


def test_orchestrator_cancellation() -> None:
    token = ThreadSafeCancellationToken()
    token.cancel()
    orch = DiagnosticOrchestrator(
        adapter=_MockAdapter(runner=_MockRunner()),
        runner=_MockRunner(),
    )
    session = orch.run_session(
        selected_tests=("network_discovery", "gateway_reachability"),
        cancel_token=token,
        environment=_dummy_env(),
    )
    assert session.cancelled is True
    assert session.overall_status == RunStatus.CANCELLED
