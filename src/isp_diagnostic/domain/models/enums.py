"""Enumerations for diagnostic status, severity, confidence, and modes."""

from enum import StrEnum


class TestStatus(StrEnum):
    """Typed status for an individual diagnostic test."""

    SUCCESS = "success"
    WARNING = "warning"
    FAILED = "failed"
    SKIPPED = "skipped"
    UNSUPPORTED = "unsupported"
    CANCELLED = "cancelled"
    INCONCLUSIVE = "inconclusive"


class RunStatus(StrEnum):
    """Overall status of a diagnostic run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DiagnosticMode(StrEnum):
    """User-selectable diagnostic depth."""

    QUICK = "quick"
    FULL = "full"


class Severity(StrEnum):
    """Severity level for an evidence-linked finding."""

    INFO = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Confidence(StrEnum):
    """Confidence level for an evidence-linked finding."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class CGNATClassification(StrEnum):
    """Evidence-based CGNAT likelihood classification."""

    LIKELY_CGNAT = "likely_cgnat"
    POSSIBLE_UPSTREAM_NAT = "possible_upstream_nat"
    NO_CGNAT_OBSERVED = "no_cgnat_observed"
    CANNOT_DETERMINE = "cannot_determine"


class PlatformType(StrEnum):
    """Supported or detected operating system platform."""

    MACOS = "macos"
    WINDOWS = "windows"
    LINUX = "linux"
    UNKNOWN = "unknown"
