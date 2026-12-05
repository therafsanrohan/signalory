"""Report export orchestrator enforcing privacy approval and safe paths."""

from pathlib import Path

from isp_diagnostic.application.privacy.models import RedactedReportData
from isp_diagnostic.application.privacy.redactor import compute_approval_hash
from isp_diagnostic.infrastructure.reporting.html_renderer import render_html_report
from isp_diagnostic.infrastructure.reporting.models import ReportMetadata
from isp_diagnostic.infrastructure.reporting.pdf_renderer import render_pdf_report


def _validate_output_path(output_path: Path) -> Path:
    if ".." in output_path.parts:
        raise ValueError(f"Unsafe output path containing '..': {output_path}")
    return output_path


def export_report(
    metadata: ReportMetadata,
    approved_data: RedactedReportData,
    *,
    output_path: Path,
    fmt: str,
) -> Path:
    """Export an approved, sanitized report to HTML or PDF."""
    if not approved_data.approved:
        raise PermissionError("Explicit privacy approval is required before exporting a report.")
    expected_hash = compute_approval_hash(approved_data.redacted_text, approved_data.decisions)
    if not approved_data.redacted_hash or approved_data.redacted_hash != expected_hash:
        raise PermissionError("Privacy approval is stale or invalid; please re-approve.")

    safe_path = _validate_output_path(output_path)
    safe_path.parent.mkdir(parents=True, exist_ok=True)
    html_content = render_html_report(metadata, approved_data)

    normalized_fmt = fmt.strip().lower()
    if normalized_fmt == "html":
        safe_path.write_text(html_content, encoding="utf-8")
        return safe_path
    if normalized_fmt == "pdf":
        return render_pdf_report(html_content, safe_path)
    raise ValueError(f"Unsupported export format: {fmt!r}")
