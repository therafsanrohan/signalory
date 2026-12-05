"""Domain-independent models for throughput measurement and resource limits."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from isp_diagnostic.domain.models.enums import TestStatus


class TransferDirection(StrEnum):
    """Direction of a throughput transfer."""

    DOWNLOAD = "download"
    UPLOAD = "upload"


@dataclass(frozen=True)
class ThroughputLimits:
    """Conservative, configurable resource limits for throughput testing."""

    max_duration_seconds: float = 15.0
    max_download_bytes: int = 25_000_000
    max_upload_bytes: int = 10_000_000
    max_concurrency: int = 1
    request_timeout_seconds: float = 10.0
    max_retries: int = 0

    def __post_init__(self) -> None:
        if self.max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be positive.")
        if self.max_download_bytes <= 0 or self.max_upload_bytes <= 0:
            raise ValueError("max_download_bytes and max_upload_bytes must be positive.")
        if self.max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1.")
        if self.request_timeout_seconds <= 0:
            raise ValueError("request_timeout_seconds must be positive.")
        if self.max_retries < 0:
            raise ValueError("max_retries must be >= 0.")


@dataclass(frozen=True)
class TransferMeasurement:
    """Result of a single download or upload throughput measurement."""

    direction: TransferDirection
    status: TestStatus
    mbps: float | None
    bytes_transferred: int
    elapsed_seconds: float
    provider_name: str
    server_identity: str | None
    timestamp: datetime
    partial: bool = False
    error_message: str | None = None
    limitations: tuple[str, ...] = ()


def calculate_mbps(bytes_transferred: int, elapsed_seconds: float) -> float:
    """Calculate throughput in Mbps: `(bytes * 8) / elapsed_seconds / 1_000_000`."""
    if bytes_transferred < 0:
        raise ValueError("bytes_transferred must be non-negative.")
    if elapsed_seconds <= 0:
        raise ValueError("elapsed_seconds must be positive.")
    return (bytes_transferred * 8.0) / elapsed_seconds / 1_000_000.0
