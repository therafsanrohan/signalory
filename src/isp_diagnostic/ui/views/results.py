"""Results, expandable findings, and raw diagnostic output viewer."""

from PySide6.QtWidgets import (
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic.application.orchestrator import DiagnosticSessionResult


class ResultsView(QWidget):
    """Displays session summary, expandable findings, measurements, and raw output."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_text = ""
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

    def render_session(self, session: DiagnosticSessionResult) -> None:
        """Render a completed or historical DiagnosticSessionResult."""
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
