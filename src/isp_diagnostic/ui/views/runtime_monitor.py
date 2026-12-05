"""Developer-accessible real-time runtime & synchronization monitor view."""

from PySide6.QtWidgets import QLabel, QListWidget, QVBoxLayout, QWidget

from isp_diagnostic.application.runtime_monitor import RuntimeSnapshot


class RuntimeMonitorView(QWidget):
    """Displays live GUI, worker, orchestrator, and SQLite telemetry."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.title_label = QLabel("Runtime & System Synchronization Monitor")
        self.title_label.setStyleSheet("font-size: 16px; font-weight: 700;")

        self.gui_label = QLabel("GUI: responsive (age: 0.00s)")
        self.worker_label = QLabel("Worker: idle")
        self.storage_label = QLabel("Storage: idle")

        self.events_list = QListWidget()

        layout.addWidget(self.title_label)
        layout.addWidget(self.gui_label)
        layout.addWidget(self.worker_label)
        layout.addWidget(self.storage_label)
        layout.addWidget(self.events_list)

    def render_snapshot(self, snap: RuntimeSnapshot) -> None:
        self.gui_label.setText(
            f"GUI: {snap.gui.status} (heartbeat age: {snap.gui.heartbeat_age_s:.2f}s)"
        )
        worker_parts = [f"Worker: {snap.worker.state}"]
        if snap.worker.thread_id is not None:
            worker_parts.append(f"tid={snap.worker.thread_id}")
        if snap.worker.current_task:
            worker_parts.append(f"task={snap.worker.current_task}")
        if snap.worker.elapsed_s is not None:
            worker_parts.append(f"elapsed={snap.worker.elapsed_s:.1f}s")
        if snap.worker.last_progress_age_s is not None:
            worker_parts.append(f"progress_age={snap.worker.last_progress_age_s:.1f}s")
        if snap.worker.error:
            worker_parts.append(f"error={snap.worker.error}")
        self.worker_label.setText(" | ".join(worker_parts))

        storage_parts = [f"Storage: {snap.storage.status}"]
        if snap.storage.last_session_id:
            storage_parts.append(f"session={snap.storage.last_session_id}")
        if snap.storage.reload_verified is not None:
            storage_parts.append(f"verified={snap.storage.reload_verified}")
        if snap.storage.error:
            storage_parts.append(f"error={snap.storage.error}")
        self.storage_label.setText(" | ".join(storage_parts))

        self.events_list.clear()
        for item in snap.recent_events:
            self.events_list.addItem(item)
        if snap.recent_events:
            self.events_list.scrollToBottom()

    def apply_strings(self, s: dict[str, str]) -> None:
        self.title_label.setText(
            s.get("monitor_title", "Runtime & System Synchronization Monitor")
        )
