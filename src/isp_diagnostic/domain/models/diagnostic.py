"""Core diagnostic run, test result, measurement, finding, and evidence models."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from isp_diagnostic.domain.models.enums import (
    Confidence,
    DiagnosticMode,
    PlatformType,
    RunStatus,
    Severity,
    TestStatus,
)


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(UTC)


@dataclass(frozen=True)
class Measurement:
    """A quantitative measurement collected during a diagnostic test."""

    name: str
    value: float | int | str | None
    unit: str
    sample_count: int = 1
    min_val: float | None = None
    median_val: float | None = None
    p95_val: float | None = None
    max_val: float | None = None
    method: str = ""
    timestamp: datetime = field(default_factory=utc_now)


@dataclass
class TestResult:
    """Normalized outcome of a single diagnostic test."""

    test_id: str
    run_id: str
    test_type: str
    status: TestStatus
    started_at: datetime = field(default_factory=utc_now)
    finished_at: datetime | None = None
    duration_ms: float | None = None
    target: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    measurements: list[Measurement] = field(default_factory=list)
    normalized_data: dict[str, Any] = field(default_factory=dict)
    raw_output: str | None = None
    raw_output_reference: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    tool_name: str | None = None
    tool_version: str | None = None
    limitations: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Evidence:
    """Traceable link between a finding and supporting test measurements/output."""

    evidence_id: str
    test_result_id: str
    description: str
    measurement_refs: tuple[str, ...] = ()
    raw_output_reference: str | None = None


@dataclass(frozen=True)
class Finding:
    """Rule-based interpretation linked to measurement evidence and caveats."""

    finding_id: str
    run_id: str
    category: str
    severity: Severity
    confidence: Confidence
    title: str
    explanation: str
    evidence_ids: tuple[str, ...]
    limitations: tuple[str, ...] = ()
    recommended_next_step: str = ""


@dataclass(frozen=True)
class ConsentFlags:
    """Explicit user consent state for external requests and traffic."""

    external_ip_lookup: bool = False
    throughput_test: bool = False


@dataclass
class DiagnosticRun:
    """Top-level record of a user-initiated diagnostic session."""

    run_id: str
    mode: DiagnosticMode
    platform: PlatformType
    os_version: str
    app_version: str
    started_at: datetime = field(default_factory=utc_now)
    finished_at: datetime | None = None
    selected_interface_id: str | None = None
    status: RunStatus = RunStatus.PENDING
    consent_flags: ConsentFlags = field(default_factory=ConsentFlags)
    test_results: list[TestResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
