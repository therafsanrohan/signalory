"""High-level privacy preview helper."""

from collections.abc import Mapping

from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.application.privacy.models import (
    PrivacyInspectionResult,
    RedactedReportData,
)
from isp_diagnostic.application.privacy.redactor import apply_redactions
from isp_diagnostic.application.privacy.scanner import inspect_session


def build_privacy_preview(
    session: DiagnosticSessionResult,
    *,
    complaint_text: str = "",
    subscriber_ids: tuple[str, ...] = (),
    decisions: Mapping[str, bool] | None = None,
) -> tuple[PrivacyInspectionResult, RedactedReportData]:
    """Inspect session/complaint data and return both findings and sanitized preview."""
    inspection = inspect_session(
        session,
        complaint_text=complaint_text,
        subscriber_ids=subscriber_ids,
    )
    redacted = apply_redactions(inspection, decisions=decisions)
    return inspection, redacted
