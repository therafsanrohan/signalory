"""Live diagnostic progress view with cancellation."""

import time

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic.application.execution_tracker import ExecutionTracker
from isp_diagnostic.application.orchestrator import ProgressEvent


class ProgressView(QWidget):
    """Displays real-time orchestration progress and cancellation control."""

    cancel_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._started_monotonic: float | None = None
        self._tracker = ExecutionTracker()
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._update_elapsed_label)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.status_label = QLabel()
        self.status_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.timer_label = QLabel("Elapsed Time: 00:00:00")
        self.timer_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #0f172a;")
        self.meta_label = QLabel("Tests: 0 / 0 | Elapsed: 0.0s")
        self.meta_label.setStyleSheet("font-size: 12px; color: #64748b;")
        self.counters_label = QLabel(
            "Total: 0 | Completed: 0 | Passed: 0 | Warning: 0 | Failed: 0"
            " | Skipped: 0 | Cancelled: 0 | Inconclusive: 0 | Remaining: 0"
        )
        self.counters_label.setStyleSheet("font-size: 12px; color: #334155;")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)

        btn_row = QHBoxLayout()
        self.cancel_btn = QPushButton()
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        btn_row.addStretch(1)
        btn_row.addWidget(self.cancel_btn)

        self.tracker_list = QListWidget()
        self.events_list = QListWidget()

        layout.addWidget(self.status_label)
        layout.addWidget(self.timer_label)
        layout.addWidget(self.meta_label)
        layout.addWidget(self.counters_label)
        layout.addWidget(self.progress_bar)
        layout.addLayout(btn_row)
        layout.addWidget(self.tracker_list)
        layout.addWidget(self.events_list)

    def _update_elapsed_label(self) -> None:
        if self._started_monotonic is None:
            self.timer_label.setText("Elapsed Time: 00:00:00")
            return
        elapsed = max(0, int(time.monotonic() - self._started_monotonic))
        hours, rem = divmod(elapsed, 3600)
        minutes, seconds = divmod(rem, 60)
        self.timer_label.setText(f"Elapsed Time: {hours:02d}:{minutes:02d}:{seconds:02d}")

    def reset_for_run(self, running_text: str) -> None:
        self._started_monotonic = time.monotonic()
        self._tracker = ExecutionTracker()
        self._update_elapsed_label()
        self._elapsed_timer.start()
        self.progress_bar.setValue(0)
        self.status_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.status_label.setText(running_text)
        self.meta_label.setText("Tests: 0 / 0 | Elapsed: 0.0s")
        self.events_list.clear()
        self._refresh_tracker_ui()
        self.cancel_btn.setEnabled(True)

    def record_event(self, event: ProgressEvent) -> None:
        self.progress_bar.setValue(int(event.progress_percent))
        self.meta_label.setText(
            f"Tests: {event.completed_tests} / {event.total_tests}"
            f" | Elapsed: {event.elapsed_seconds:.1f}s"
        )
        if event.is_running:
            self._tracker.mark_running(event.diagnostic_id, event.timestamp)
            self.status_label.setText(event.stage)
            line = f"[RUNNING] {event.diagnostic_id}: {event.stage}"
        else:
            self._tracker.mark_completed(
                event.diagnostic_id,
                status=event.status,
                timestamp=event.timestamp,
                has_result=event.status.value in {"success", "warning"},
                summary=event.stage,
                error=event.warning,
            )
            self.status_label.setText(f"{event.stage} ({event.status.value})")
            line = f"[{event.status.value.upper()}] {event.diagnostic_id}: {event.stage}"
        if event.warning:
            line += f" — {event.warning}"
        self.events_list.addItem(line)
        self.events_list.scrollToBottom()
        self._refresh_tracker_ui()

    def _refresh_tracker_ui(self) -> None:
        c = self._tracker.counters()
        self.counters_label.setText(
            f"Total: {c.total} | Completed: {c.completed} | Passed: {c.passed}"
            f" | Warning: {c.warning} | Failed: {c.failed} | Skipped: {c.skipped}"
            f" | Cancelled: {c.cancelled} | Inconclusive: {c.inconclusive}"
            f" | Remaining: {c.remaining}"
        )
        self.tracker_list.clear()
        for rec in self._tracker.records():
            dur = f"{rec.duration_s:.2f}s" if rec.duration_s is not None else "-"
            detail = rec.error or rec.summary or ""
            text = f"[{rec.status.upper()}] {rec.name} ({dur})"
            if detail:
                text += f" — {detail}"
            self.tracker_list.addItem(text)

    def mark_finished(self, text: str) -> None:
        self._elapsed_timer.stop()
        self._update_elapsed_label()
        self.progress_bar.setValue(100)
        self.status_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        self.status_label.setText(text)
        self.cancel_btn.setEnabled(False)

    def mark_failed(self, text: str) -> None:
        self._elapsed_timer.stop()
        self._update_elapsed_label()
        self.status_label.setStyleSheet("font-size: 14px; font-weight: 600; color: #dc2626;")
        self.status_label.setText(text)
        self.events_list.addItem(f"[ERROR] {text}")
        self.events_list.scrollToBottom()
        self.cancel_btn.setEnabled(False)

    def apply_strings(self, s: dict[str, str]) -> None:
        self.cancel_btn.setText(s["cancel_btn"])
        if not self.cancel_btn.isEnabled() and self.events_list.count() == 0:
            self.status_label.setText(s["status_ready"])
