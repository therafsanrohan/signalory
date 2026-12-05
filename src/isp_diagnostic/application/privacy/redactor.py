"""Deterministic, non-mutating redactor."""

import hashlib
import json
from collections.abc import Mapping

from isp_diagnostic.application.privacy.models import (
    PrivacyInspectionResult,
    RedactedReportData,
)


def compute_approval_hash(
    original_text: str,
    decisions: Mapping[str, bool],
) -> str:
    """Compute a deterministic SHA-256 hash binding approval to content and decisions."""
    payload = json.dumps(
        {"text": original_text, "decisions": dict(sorted(decisions.items()))},
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def apply_redactions(
    inspection: PrivacyInspectionResult,
    decisions: Mapping[str, bool] | None = None,
    *,
    approved: bool = False,
) -> RedactedReportData:
    """Produce sanitized text according to user redaction decisions."""
    resolved_decisions: dict[str, bool] = {}
    redacted = inspection.original_text
    applied = 0

    # Replace longer values first to prevent partial-substring collisions.
    ordered = sorted(inspection.findings, key=lambda f: len(f.value), reverse=True)
    for finding in ordered:
        should_redact = (
            decisions[finding.finding_id]
            if (decisions is not None and finding.finding_id in decisions)
            else finding.default_redact
        )
        resolved_decisions[finding.finding_id] = should_redact
        if should_redact and finding.value in redacted:
            redacted = redacted.replace(finding.value, finding.suggested_replacement)
            applied += 1

    return RedactedReportData(
        redacted_text=redacted,
        applied_count=applied,
        decisions=resolved_decisions,
        content_hash=compute_approval_hash(inspection.original_text, resolved_decisions),
        redacted_hash=compute_approval_hash(redacted, resolved_decisions),
        approved=approved,
    )
