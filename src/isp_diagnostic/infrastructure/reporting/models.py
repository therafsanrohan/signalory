"""Models for sanitized HTML and PDF diagnostic report generation."""

from dataclasses import dataclass
from datetime import datetime

from isp_diagnostic import __version__


@dataclass(frozen=True)
class ReportMetadata:
    """Non-sensitive metadata for report headers and footers."""

    session_id: str
    mode: str
    overall_status: str
    generated_at: datetime
    environment_summary: str = ""
    app_version: str = __version__
