"""MainWindow shell with sidebar navigation, worker lifecycle, and localization."""

import logging

from PySide6.QtCore import QSettings, QThread, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from isp_diagnostic.app.config import AppSettings
from isp_diagnostic.application.history import SessionRepositoryProtocol
from isp_diagnostic.application.orchestrator import (
    DiagnosticOrchestrator,
    DiagnosticSessionResult,
    ProgressEvent,
)
from isp_diagnostic.application.runtime_monitor import GuiWatchdog, RuntimeMonitor
from isp_diagnostic.domain.models.diagnostic import ConsentFlags
from isp_diagnostic.domain.models.enums import DiagnosticMode
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.localization.strings import get_strings
from isp_diagnostic.ui.theme import build_light_stylesheet
from isp_diagnostic.ui.views import (
    DashboardView,
    HistoryView,
    ProgressView,
    ResultsView,
    SettingsView,
)
from isp_diagnostic.ui.views.runtime_monitor import RuntimeMonitorView
from isp_diagnostic.ui.workers import DiagnosticWorker


class MainWindow(QMainWindow):
    """Main desktop window coordinating views, background worker, and history."""

    def __init__(
        self,
        *,
        settings: AppSettings,
        orchestrator: DiagnosticOrchestrator,
        repository: SessionRepositoryProtocol,
        environment: EnvironmentInfo,
        qt_settings: QSettings | None = None,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._orchestrator = orchestrator
        self._repository = repository
        self._environment = environment
        self._qt_settings = qt_settings or QSettings("Signalory", "ISPDiagnostic")
        saved_lang = self._qt_settings.value("language", settings.language)
        self._language = saved_lang if saved_lang in {"en", "bn"} else settings.language

        self._thread: QThread | None = None
        self._worker: DiagnosticWorker | None = None
        self._closing: bool = False
        self._runtime_monitor = RuntimeMonitor()
        self._gui_watchdog = GuiWatchdog(self._runtime_monitor)
        self._gui_watchdog.start()
        self._heartbeat_timer = QTimer(self)
        self._heartbeat_timer.setInterval(1000)
        self._heartbeat_timer.timeout.connect(self._on_gui_heartbeat)
        self._heartbeat_timer.start()

        self.resize(1040, 700)
        self.setStyleSheet(build_light_stylesheet())
        self._build_ui()
        self._apply_language()
        self.refresh_history()

    def _build_ui(self) -> None:
        container = QWidget()
        root = QHBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(200)
        for _ in range(6):
            self.sidebar.addItem("")

        self.stack = QStackedWidget()
        self.dashboard_view = DashboardView()
        self.progress_view = ProgressView()
        self.results_view = ResultsView()
        self.history_view = HistoryView()
        self.settings_view = SettingsView(initial_language=self._language)
        self.monitor_view = RuntimeMonitorView()

        self.stack.addWidget(self.dashboard_view)
        self.stack.addWidget(self.progress_view)
        self.stack.addWidget(self.results_view)
        self.stack.addWidget(self.history_view)
        self.stack.addWidget(self.settings_view)
        self.stack.addWidget(self.monitor_view)

        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        self.dashboard_view.start_requested.connect(self.start_diagnosis)
        self.progress_view.cancel_requested.connect(self.cancel_diagnosis)
        self.history_view.refresh_requested.connect(self.refresh_history)
        self.history_view.open_session_requested.connect(self._open_session)
        self.settings_view.language_changed.connect(self.set_language)
        self.settings_view.clear_history_confirmed.connect(self._clear_history)

        root.addWidget(self.sidebar)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(container)

    def _apply_language(self) -> None:
        s = get_strings(self._language)
        self.setWindowTitle(s["app_title"])
        nav_keys = [
            "nav_dashboard",
            "nav_progress",
            "nav_results",
            "nav_history",
            "nav_settings",
        ]
        for idx, key in enumerate(nav_keys):
            item = self.sidebar.item(idx)
            if item is not None:
                item.setText(s[key])
        monitor_item = self.sidebar.item(5)
        if monitor_item is not None:
            monitor_item.setText("Runtime Monitor")

        self.dashboard_view.apply_strings(s)
        self.dashboard_view.set_environment(self._environment, s["env_unavailable"])
        self.progress_view.apply_strings(s)
        self.results_view.apply_strings(s)
        self.history_view.apply_strings(s)
        self.settings_view.apply_strings(s)

    def set_language(self, language: str) -> None:
        """Switch UI language at runtime and persist preference."""
        if language not in {"en", "bn"}:
            return
        self._language = language
        self._qt_settings.setValue("language", language)
        self._apply_language()
        self.refresh_history()

    def start_diagnosis(self, mode: DiagnosticMode, consent: ConsentFlags) -> None:
        """Start a non-blocking diagnostic session on a background QThread."""
        if self._thread is not None or self._closing:
            return

        s = get_strings(self._language)
        self.dashboard_view.set_running(True)
        self.progress_view.reset_for_run(s["status_running"])
        self.sidebar.setCurrentRow(1)

        self._thread = QThread(self)
        self._worker = DiagnosticWorker(
            orchestrator=self._orchestrator,
            mode=mode,
            consent_flags=consent,
            runtime_monitor=self._runtime_monitor,
        )
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress_updated.connect(self._on_progress)
        self._worker.session_finished.connect(self._on_session_finished)
        self._worker.session_failed.connect(self._on_session_failed)
        self._worker.session_finished.connect(self._thread.quit)
        self._worker.session_failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_worker)
        self._thread.start()

    def cancel_diagnosis(self) -> None:
        """Request cooperative cancellation of the active worker."""
        if self._worker is not None:
            s = get_strings(self._language)
            self._worker.cancel()
            self.progress_view.status_label.setText(s["status_cancelling"])
            self.progress_view.cancel_btn.setEnabled(False)

    def _on_progress(self, event: ProgressEvent) -> None:
        self.progress_view.record_event(event)

    def _on_session_finished(self, session: DiagnosticSessionResult) -> None:
        logger = logging.getLogger("isp_diagnostic")
        logger.info(
            "MainWindow received session %s (results=%d, findings=%d)",
            session.session_id,
            len(session.results),
            len(session.findings),
        )
        s = get_strings(self._language)
        self.progress_view.mark_finished(
            s["status_cancelled"] if session.cancelled else s["status_done"]
        )
        self.results_view.render_session(session)
        self._runtime_monitor.record_db_save_start(session.session_id)
        try:
            self._repository.save_session(session)
            verified = self._repository.get_session(session.session_id) is not None
            self._runtime_monitor.record_db_save_success(
                session.session_id,
                reload_verified=verified,
            )
            logger.info("Saved session %s to SQLite (verified=%s)", session.session_id, verified)
            self.refresh_history()
        except Exception as exc:
            self._runtime_monitor.record_db_save_error(session.session_id, str(exc))
            logger.exception("Failed to persist session %s: %s", session.session_id, exc)
        self.monitor_view.render_snapshot(self._runtime_monitor.snapshot())
        self.sidebar.setCurrentRow(2)

    def _on_gui_heartbeat(self) -> None:
        self._runtime_monitor.record_gui_heartbeat()
        if self.stack.currentWidget() is self.monitor_view:
            self.monitor_view.render_snapshot(self._runtime_monitor.snapshot())

    def _on_session_failed(self, error_msg: str) -> None:
        s = get_strings(self._language)
        self.progress_view.mark_failed(f"{s['status_error']} ({error_msg})")

    def _cleanup_worker(self) -> None:
        self.dashboard_view.set_running(False)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        if self._thread is not None:
            self._thread.deleteLater()
            self._thread = None
        if self._closing:
            self.close()

    def refresh_history(self) -> None:
        """Reload saved sessions from the SQLite repository."""
        s = get_strings(self._language)
        try:
            sessions = self._repository.list_sessions(limit=50)
            self.history_view.set_sessions(sessions)
            self.dashboard_view.set_last_session(
                sessions[0] if sessions else None,
                s["prev_empty"],
            )
        except Exception:
            self.history_view.set_error(s["history_error"])
            self.dashboard_view.set_last_session(None, s["prev_empty"])

    def _open_session(self, session_id: str) -> None:
        loaded = self._repository.get_session(session_id)
        if loaded is not None:
            self.results_view.render_session(loaded)
            self.sidebar.setCurrentRow(2)

    def _clear_history(self) -> None:
        self._repository.delete_all_history()
        self.refresh_history()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        """Asynchronously cancel active worker and defer close until thread exits."""
        if self._thread is not None and self._thread.isRunning():
            event.ignore()
            if not self._closing:
                self._closing = True
                self.cancel_diagnosis()
                self._thread.quit()
            return
        self._heartbeat_timer.stop()
        self._gui_watchdog.stop()
        event.accept()
        super().closeEvent(event)
