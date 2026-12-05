"""A4 PDF report renderer using PySide6 QPdfWriter and QTextDocument."""

from pathlib import Path

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter, QTextDocument


def render_pdf_report(html_content: str, output_path: Path) -> Path:
    """Render sanitized HTML report content to an A4 portrait PDF file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    writer = QPdfWriter(str(output_path))
    layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Portrait,
        QMarginsF(15, 15, 15, 15),
        QPageLayout.Unit.Millimeter,
    )
    writer.setPageLayout(layout)
    writer.setTitle("Signalory ISP Diagnostic Report")
    writer.setCreator("Signalory")

    doc = QTextDocument()
    doc.setHtml(html_content)
    doc.print_(writer)
    return output_path
