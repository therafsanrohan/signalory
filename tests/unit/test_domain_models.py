"""Unit tests for core domain models and architectural boundaries."""

import ast
from pathlib import Path

from isp_diagnostic.domain.models import (
    CGNATClassification,
    Confidence,
    ConsentFlags,
    DiagnosticMode,
    DiagnosticRun,
    Evidence,
    Finding,
    Measurement,
    PlatformType,
    RunStatus,
    Severity,
    TestResult,
    TestStatus,
)


def test_diagnostic_run_defaults() -> None:
    run = DiagnosticRun(
        run_id="run-001",
        mode=DiagnosticMode.QUICK,
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        app_version="0.1.0",
    )
    assert run.status == RunStatus.PENDING
    assert run.consent_flags == ConsentFlags(external_ip_lookup=False, throughput_test=False)
    assert run.test_results == []
    assert run.findings == []
    assert run.evidence == []


def test_test_result_and_evidence_linking() -> None:
    measurement = Measurement(
        name="gateway_rtt_median",
        value=2.4,
        unit="ms",
        sample_count=10,
        min_val=1.8,
        median_val=2.4,
        p95_val=4.1,
        max_val=4.5,
        method="icmp_echo",
    )
    result = TestResult(
        test_id="test-001",
        run_id="run-001",
        test_type="gateway_reachability",
        status=TestStatus.SUCCESS,
        target="192.168.1.1",
        measurements=[measurement],
    )
    evidence = Evidence(
        evidence_id="ev-001",
        test_result_id=result.test_id,
        description="Gateway responded to 10/10 probes.",
        measurement_refs=("gateway_rtt_median",),
    )
    finding = Finding(
        finding_id="find-001",
        run_id="run-001",
        category="local_network",
        severity=Severity.INFO,
        confidence=Confidence.HIGH,
        title="Local gateway reachable",
        explanation="Observed median latency of 2.4 ms to the default gateway.",
        evidence_ids=(evidence.evidence_id,),
        limitations=("Gateway ICMP response does not test Wi-Fi interference under load.",),
    )
    assert finding.evidence_ids == ("ev-001",)
    assert result.status == TestStatus.SUCCESS
    assert CGNATClassification.CANNOT_DETERMINE.value == "cannot_determine"


def test_domain_layer_has_no_ui_or_platform_imports() -> None:
    domain_root = Path(__file__).resolve().parents[2] / "src" / "isp_diagnostic" / "domain"
    forbidden_prefixes = ("PySide6", "isp_diagnostic.ui", "isp_diagnostic.platforms")

    for py_file in domain_root.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"Forbidden import {alias.name} in {py_file}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"Forbidden import {node.module} in {py_file}"
                )
