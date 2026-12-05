"""Integration tests for HTML and PDF report export and privacy approval boundary."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from isp_diagnostic.application.privacy import apply_redactions, inspect_text
from isp_diagnostic.application.privacy.models import PrivacyInspectionResult
from isp_diagnostic.infrastructure.reporting import ReportMetadata, export_report


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication(["pytest-reporting"])


def _metadata() -> ReportMetadata:
    return ReportMetadata(
        session_id="sess-rep-1",
        mode="quick",
        overall_status="completed",
        generated_at=datetime(2026, 12, 6, 15, 0, 0, tzinfo=UTC),
        environment_summary="macOS (arm64)",
    )


def test_export_rejected_without_privacy_approval(tmp_path: Path) -> None:
    inspection = PrivacyInspectionResult(findings=(), original_text="93.184.216.34")
    unapproved = apply_redactions(inspection, approved=False)
    with pytest.raises(PermissionError):
        export_report(_metadata(), unapproved, output_path=tmp_path / "r.html", fmt="html")


def test_html_export_escapes_untrusted_text_and_redacts_ips(tmp_path: Path) -> None:
    raw = "Public IP: 93.184.216.34\nUntrusted: <script>alert(1)</script>"
    findings = inspect_text(raw)
    inspection = PrivacyInspectionResult(findings=tuple(findings), original_text=raw)
    approved = apply_redactions(inspection, approved=True)

    out = export_report(_metadata(), approved, output_path=tmp_path / "report.html", fmt="html")
    content = out.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "93.184.216.34" not in content
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in content
    assert "<script>" not in content
    assert "Executive Summary" in content
    assert "Privacy Notice:" in content


def test_pdf_export_generates_valid_pdf(qapp: QApplication, tmp_path: Path) -> None:
    del qapp
    raw = "Gateway OK.\n" + ("Line of diagnostic evidence.\n" * 120)
    inspection = PrivacyInspectionResult(findings=(), original_text=raw)
    approved = apply_redactions(inspection, approved=True)

    out = export_report(_metadata(), approved, output_path=tmp_path / "report.pdf", fmt="pdf")
    data = out.read_bytes()
    assert data.startswith(b"%PDF-")
    assert len(data) > 1000


def test_export_rejects_unsafe_path_and_unknown_format(tmp_path: Path) -> None:
    inspection = PrivacyInspectionResult(findings=(), original_text="ok")
    approved = apply_redactions(inspection, approved=True)

    with pytest.raises(ValueError):
        export_report(_metadata(), approved, output_path=tmp_path / ".." / "bad.html", fmt="html")
    with pytest.raises(ValueError):
        export_report(_metadata(), approved, output_path=tmp_path / "out.docx", fmt="docx")


def test_stale_or_tampered_approval_rejected(tmp_path: Path) -> None:
    from dataclasses import replace

    inspection = PrivacyInspectionResult(findings=(), original_text="clean")
    approved = apply_redactions(inspection, approved=True)
    tampered = replace(approved, redacted_text="tampered")
    with pytest.raises(PermissionError):
        export_report(_metadata(), tampered, output_path=tmp_path / "t.html", fmt="html")


def test_bangla_unicode_pdf_generation(qapp: QApplication, tmp_path: Path) -> None:
    del qapp
    bangla_sample = (
        "সিগন্যালরি নেটওয়ার্ক রিপোর্ট — যুক্তাক্ষর (ব্রডব্যান্ড, সংযোগ, পরীক্ষা), "
        "কার ও ফলা (কী, সূর্য, প্রিয়), বাংলা যতিচিহ্ন (।, ?), এবং English 20.5 ms।"
    )
    inspection = PrivacyInspectionResult(findings=(), original_text=bangla_sample)
    approved = apply_redactions(inspection, approved=True)
    out = export_report(_metadata(), approved, output_path=tmp_path / "bn.pdf", fmt="pdf")
    assert out.read_bytes().startswith(b"%PDF-")
