"""Live diagnostic progress view with cancellation."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic.application.orchestrator import ProgressEvent


class ProgressView(QWidget):
    """Displays real-time orchestration progress and cancellation control."""

    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.status_label = QLabel()
        self.status_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)

        btn_row = QHBoxLayout()
        self.cancel_btn = QPushButton()
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        btn_row.addStretch(1)
        btn_row.addWidget(self.cancel_btn)

        self.events_list = QListWidget()

        layout.addWidget(self.status_label)
        layout.addWidget(self.progress_bar)
        layout.addLayout(btn_row)
        layout.addWidget(self.events_list)

    def reset_for_run(self, running_text: str) -> None:
        self.progress_bar.setValue(0)
        self.status_label.setText(running_text)
        self.events_list.clear()
        self.cancel_btn.setEnabled(True)

    def record_event(self, event: ProgressEvent) -> None:
        self.progress_bar.setValue(int(event.progress_percent))
        self.status_label.setText(f"{event.stage} ({event.status.value})")
        line = f"[{event.status.value.upper()}] {event.diagnostic_id}: {event.stage}"
        if event.warning:
            line += f" — {event.warning}"
        self.events_list.addItem(line)

    def mark_finished(self, text: str) -> None:
        self.progress_bar.setValue(100)
        self.status_label.setText(text)
        self.cancel_btn.setEnabled(False)

    def apply_strings(self, s: dict[str, str]) -> None:
        self.cancel_btn.setText(s["cancel_btn"])
        if not self.cancel_btn.isEnabled() and self.events_list.count() == 0:
            self.status_label.setText(s["status_ready"])
