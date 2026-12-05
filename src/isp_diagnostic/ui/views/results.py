"""Results, expandable findings, and raw diagnostic output viewer."""

from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic.application.complaints import (
    ComplaintUserDetails,
    generate_isp_complaint,
)
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.application.privacy import (
    RedactedReportData,
    apply_redactions,
    inspect_session,
)
from isp_diagnostic.domain.models.diagnostic import utc_now
from isp_diagnostic.infrastructure.reporting import ReportMetadata, export_report


class ResultsView(QWidget):
    """Displays session summary, expandable findings, measurements, and raw output."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_text = ""
        self._current_session: DiagnosticSessionResult | None = None
        self._approved_report_data: RedactedReportData | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self.summary_label = QLabel("-")
        self.summary_label.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.summary_label)

        splitter = QSplitter()

        # Left: Findings + details
        left = QWidget()
        left_layout = QVBoxLayout(left)
        self.findings_header = QLabel()
        self.findings_header.setStyleSheet("font-weight: 600;")
        self.findings_list = QListWidget()
        self.findings_list.currentItemChanged.connect(self._on_finding_selected)
        self.finding_detail = QPlainTextEdit()
        self.finding_detail.setReadOnly(True)
        self.finding_detail.setMaximumHeight(160)
        left_layout.addWidget(self.findings_header)
        left_layout.addWidget(self.findings_list)
        left_layout.addWidget(self.finding_detail)

        # Right: Results table + Raw output
        right = QWidget()
        right_layout = QVBoxLayout(right)
        self.results_header = QLabel()
        self.results_header.setStyleSheet("font-weight: 600;")
        self.results_table = QTableWidget(0, 4)
        self.results_table.setHorizontalHeaderLabels(
            ["Diagnostic", "Status", "Duration (ms)", "Target"]
        )
        self.raw_header = QLabel()
        self.raw_header.setStyleSheet("font-weight: 600;")
        self.raw_privacy_note = QLabel()
        self.raw_privacy_note.setWordWrap(True)
        self.raw_output_view = QPlainTextEdit()
        self.raw_output_view.setReadOnly(True)

        right_layout.addWidget(self.results_header)
        right_layout.addWidget(self.results_table)
        right_layout.addWidget(self.raw_header)
        right_layout.addWidget(self.raw_privacy_note)
        right_layout.addWidget(self.raw_output_view)

        splitter.addWidget(left)
        splitter.addWidget(right)
        layout.addWidget(splitter)

        # Complaint Generator section
        self.complaint_header = QLabel("ISP Support Complaint (Editable Preview)")
        self.complaint_header.setStyleSheet("font-weight: 600; margin-top: 6px;")
        layout.addWidget(self.complaint_header)

        meta_row = QHBoxLayout()
        self.isp_input = QLineEdit()
        self.isp_input.setPlaceholderText("ISP Name (optional)")
        self.customer_input = QLineEdit()
        self.customer_input.setPlaceholderText("Your Name (optional)")
        self.account_input = QLineEdit()
        self.account_input.setPlaceholderText("Account ID (optional)")
        self.complaint_lang_combo = QComboBox()
        self.complaint_lang_combo.addItem("English", "en")
        self.complaint_lang_combo.addItem("বাংলা", "bn")
        self.regenerate_btn = QPushButton("Regenerate")
        self.regenerate_btn.clicked.connect(self.regenerate_complaint)
        self.copy_btn = QPushButton("Copy to Clipboard")
        self.copy_btn.setObjectName("PrimaryButton")
        self.copy_btn.clicked.connect(self.copy_complaint)

        meta_row.addWidget(self.isp_input)
        meta_row.addWidget(self.customer_input)
        meta_row.addWidget(self.account_input)
        meta_row.addWidget(self.complaint_lang_combo)
        meta_row.addWidget(self.regenerate_btn)
        meta_row.addWidget(self.copy_btn)
        layout.addLayout(meta_row)

        self.complaint_editor = QPlainTextEdit()
        self.complaint_editor.setMaximumHeight(140)
        self.complaint_editor.textChanged.connect(self._invalidate_approval)
        layout.addWidget(self.complaint_editor)

        # Privacy Review & Export Bar
        export_row = QHBoxLayout()
        self.privacy_status_label = QLabel("Privacy approval required before export.")
        self.approve_privacy_btn = QPushButton("Review & Approve Privacy")
        self.approve_privacy_btn.clicked.connect(self.approve_privacy)
        self.export_html_btn = QPushButton("Export HTML")
        self.export_html_btn.setEnabled(False)
        self.export_html_btn.clicked.connect(lambda: self._export_dialog("html"))
        self.export_pdf_btn = QPushButton("Export PDF")
        self.export_pdf_btn.setEnabled(False)
        self.export_pdf_btn.clicked.connect(lambda: self._export_dialog("pdf"))

        export_row.addWidget(self.privacy_status_label, 1)
        export_row.addWidget(self.approve_privacy_btn)
        export_row.addWidget(self.export_html_btn)
        export_row.addWidget(self.export_pdf_btn)
        layout.addLayout(export_row)

    def render_session(self, session: DiagnosticSessionResult) -> None:
        """Render a completed or historical DiagnosticSessionResult."""
        self._current_session = session
        self._invalidate_approval()
        self.summary_label.setText(
            f"Session: {session.session_id} | Mode: {session.mode.value} | "
            f"Status: {session.overall_status.value} | Duration: {session.duration_ms:.0f} ms"
        )
        self.findings_list.clear()
        self.finding_detail.clear()

        if not session.findings:
            self.findings_list.addItem(self._empty_text)
        else:
            for f in session.findings:
                item = QListWidgetItem(
                    f"[{f.severity.value.upper()} | {f.confidence.value}] {f.title}"
                )
                detail_lines = [
                    f.explanation,
                    f"Supporting evidence: {', '.join(f.supporting_evidence) or 'none'}",
                    f"Contradictory evidence: {', '.join(f.contradictory_evidence) or 'none'}",
                    f"Recommendation: {f.recommended_action}",
                    f"Limitations: {'; '.join(f.limitations) or 'none'}",
                ]
                item.setData(256, "\n".join(detail_lines))
                self.findings_list.addItem(item)
            self.findings_list.setCurrentRow(0)

        self.results_table.setRowCount(len(session.results))
        raw_parts: list[str] = []
        for row_idx, (diag_id, res) in enumerate(session.results.items()):
            self.results_table.setItem(row_idx, 0, QTableWidgetItem(diag_id))
            self.results_table.setItem(row_idx, 1, QTableWidgetItem(res.status.value))
            dur = f"{res.duration_ms:.1f}" if res.duration_ms is not None else "-"
            self.results_table.setItem(row_idx, 2, QTableWidgetItem(dur))
            self.results_table.setItem(row_idx, 3, QTableWidgetItem(res.target or "-"))
            if res.raw_output:
                raw_parts.append(f"=== {diag_id} ===\n{res.raw_output}")
        self.raw_output_view.setPlainText("\n\n".join(raw_parts))
        self.regenerate_complaint()

    def regenerate_complaint(self) -> None:
        """Generate editable ISP complaint text from the current session."""
        if self._current_session is None:
            return
        details = ComplaintUserDetails(
            isp_name=self.isp_input.text(),
            customer_name=self.customer_input.text(),
            account_reference=self.account_input.text(),
        )
        lang = str(self.complaint_lang_combo.currentData())
        generated = generate_isp_complaint(
            self._current_session,
            language=lang,
            user_details=details,
        )
        self.complaint_editor.setPlainText(generated.body)

    def copy_complaint(self) -> None:
        """Copy the edited complaint text to the system clipboard."""
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.complaint_editor.toPlainText())

    def _invalidate_approval(self) -> None:
        self._approved_report_data = None
        self.export_html_btn.setEnabled(False)
        self.export_pdf_btn.setEnabled(False)
        self.privacy_status_label.setText("Privacy approval required before export.")

    def approve_privacy(self) -> None:
        """Inspect session + complaint text and approve redacted data for export."""
        if self._current_session is None:
            return
        sub_ids = tuple(
            s.strip() for s in (self.customer_input.text(), self.account_input.text()) if s.strip()
        )
        inspection = inspect_session(
            self._current_session,
            complaint_text=self.complaint_editor.toPlainText(),
            subscriber_ids=sub_ids,
        )
        self._approved_report_data = apply_redactions(inspection, approved=True)
        self.export_html_btn.setEnabled(True)
        self.export_pdf_btn.setEnabled(True)
        self.privacy_status_label.setText(
            f"Privacy approved ({len(inspection.findings)} item(s) scanned, "
            f"{self._approved_report_data.applied_count} redacted)."
        )

    def _export_dialog(self, fmt: str) -> None:
        if self._current_session is None or self._approved_report_data is None:
            return
        ext = "html" if fmt == "html" else "pdf"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            f"Export {ext.upper()} Report",
            f"signalory_report.{ext}",
            f"{ext.upper()} Files (*.{ext})",
        )
        if not path_str:
            return
        metadata = ReportMetadata(
            session_id=self._current_session.session_id,
            mode=self._current_session.mode.value,
            overall_status=self._current_session.overall_status.value,
            generated_at=utc_now(),
        )
        try:
            out_path = export_report(
                metadata,
                self._approved_report_data,
                output_path=Path(path_str),
                fmt=fmt,
            )
            QMessageBox.information(self, "Export Complete", f"Saved report to:\n{out_path}")
        except Exception as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))

    def _on_finding_selected(
        self,
        current: QListWidgetItem | None,
        previous: QListWidgetItem | None,
    ) -> None:
        del previous
        if current is None:
            self.finding_detail.clear()
            return
        detail = current.data(256)
        self.finding_detail.setPlainText(str(detail) if detail else current.text())

    def apply_strings(self, s: dict[str, str]) -> None:
        self._empty_text = s["findings_empty"]
        self.findings_header.setText(s["findings_header"])
        self.results_header.setText(s["results_header"])
        self.raw_header.setText(s["raw_header"])
        self.raw_privacy_note.setText(s["raw_privacy_note"])
