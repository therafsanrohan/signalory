"""Domain-independent models for bufferbloat (idle vs loaded latency) testing."""

from dataclasses import dataclass
from enum import StrEnum


class BufferbloatClassification(StrEnum):
    """Signalory's bufferbloat classification (not a universal industry standard)."""

    MINIMAL = "minimal"
    MODERATE = "moderate"
    HIGH = "high"
    SEVERE = "severe"
    INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True)
class PhaseLatencyResult:
    """Latency measurements collected during one bufferbloat phase."""

    phase: str  # "idle" | "download_load" | "upload_load"
    target: str
    rtts_ms: tuple[float, ...]
    valid_sample_count: int
    median_ms: float | None
    p95_ms: float | None
    jitter_ms: float | None
    bytes_transferred: int = 0
    load_duration_seconds: float = 0.0
    error_message: str | None = None


@dataclass(frozen=True)
class BufferbloatResult:
    """Structured outcome of idle, download-load, and upload-load latency comparison."""

    target: str
    target_type: str
    idle: PhaseLatencyResult
    download_load: PhaseLatencyResult
    upload_load: PhaseLatencyResult
    download_increase_ms: float | None
    upload_increase_ms: float | None
    reliable: bool
    classification: BufferbloatClassification
    limitations: tuple[str, ...]
