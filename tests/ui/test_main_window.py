"""Headless PySide6 UI and DiagnosticWorker tests."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from isp_diagnostic.app.config import AppSettings
from isp_diagnostic.application.findings import FindingRecord
from isp_diagnostic.application.orchestrator import (
    DiagnosticOrchestrator,
    DiagnosticSessionResult,
    ProgressEvent,
)
from isp_diagnostic.domain.models.diagnostic import ConsentFlags, TestResult
from isp_diagnostic.domain.models.enums import (
    Confidence,
    DiagnosticMode,
    PlatformType,
    RunStatus,
    Severity,
    TestStatus,
)
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.domain.protocols import CancellationToken
from isp_diagnostic.infrastructure.storage import SqliteSessionRepository
from isp_diagnostic.ui.main_window import MainWindow
from isp_diagnostic.ui.workers import DiagnosticWorker


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication(["pytest-ui"])


def _dummy_env() -> EnvironmentInfo:
    return EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-15.0",
        architecture="arm64",
        app_version="0.1.0",
    )


def _fake_session(session_id: str = "sess-ui-1") -> DiagnosticSessionResult:
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    return DiagnosticSessionResult(
        session_id=session_id,
        mode=DiagnosticMode.QUICK,
        started_at=now,
        finished_at=now,
        duration_ms=120.0,
        overall_status=RunStatus.COMPLETED,
        environment=_dummy_env(),
        discovery=None,
        results={
            "gateway_reachability": TestResult(
                test_id="gw-1",
                run_id=session_id,
                test_type="gateway_reachability",
                status=TestStatus.SUCCESS,
                target="192.168.1.1",
                raw_output="PING 192.168.1.1: 0% loss",
            )
        },
        findings=(
            FindingRecord(
                finding_id="gw_ok",
                title="Gateway reachable",
                explanation="All probes succeeded.",
                severity=Severity.INFO,
                confidence=Confidence.HIGH,
                supporting_evidence=("test:gw-1:ok",),
                contradictory_evidence=(),
                recommended_action="None",
                limitations=(),
                related_diagnostics=("gateway_reachability",),
            ),
        ),
        warnings=(),
        skipped={},
        cancelled=False,
    )


class _FakeOrchestrator(DiagnosticOrchestrator):
    def __init__(self, *, should_fail: bool = False) -> None:
        super().__init__()
        self._should_fail = should_fail

    def run_session(
        self,
        *,
        mode: DiagnosticMode = DiagnosticMode.QUICK,
        consent_flags: ConsentFlags | None = None,
        selected_tests: object = None,
        wan_evidence: object = None,
        cancel_token: CancellationToken | None = None,
        on_progress: object = None,
        environment: EnvironmentInfo | None = None,
    ) -> DiagnosticSessionResult:
        del mode, consent_flags, selected_tests, wan_evidence, environment
        if self._should_fail:
            raise RuntimeError("boom")
        if callable(on_progress):
            on_progress(
                ProgressEvent(
                    diagnostic_id="gateway_reachability",
                    status=TestStatus.SUCCESS,
                    progress_percent=100.0,
                    stage="Completed gateway_reachability",
                    timestamp=datetime.now(UTC),
                )
            )
        res = _fake_session()
        if cancel_token is not None and cancel_token.is_cancelled():
            return DiagnosticSessionResult(
                session_id=res.session_id,
                mode=res.mode,
                started_at=res.started_at,
                finished_at=res.finished_at,
                duration_ms=res.duration_ms,
                overall_status=RunStatus.CANCELLED,
                environment=res.environment,
                discovery=None,
                results={},
                findings=(),
                warnings=(),
                skipped={},
                cancelled=True,
            )
        return res


def test_main_window_startup_localization_and_history(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    del qapp
    settings = AppSettings(data_dir=tmp_path)
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.initialize()
    qt_settings = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)

    win = MainWindow(
        settings=settings,
        orchestrator=_FakeOrchestrator(),
        repository=repo,
        environment=_dummy_env(),
        qt_settings=qt_settings,
    )
    assert "Signalory" in win.windowTitle()
    assert win.history_view.sessions_list.count() == 0

    # Switch to Bangla and back to English
    win.set_language("bn")
    assert "সিগন্যালরি" in win.windowTitle()
    win.set_language("en")

    # Simulate session completion -> renders findings, raw output, and saves to SQLite
    session = _fake_session("sess-ui-saved")
    win._on_session_finished(session)
    assert win.results_view.findings_list.count() == 1
    assert "PING 192.168.1.1" in win.results_view.raw_output_view.toPlainText()
    assert win.history_view.sessions_list.count() == 1

    # Clear history
    win._clear_history()
    assert win.history_view.sessions_list.count() == 0
    win.close()


def test_worker_emits_progress_finished_and_error() -> None:
    events: list[ProgressEvent] = []
    finished: list[DiagnosticSessionResult] = []
    failed: list[str] = []

    worker_ok = DiagnosticWorker(
        orchestrator=_FakeOrchestrator(),
        mode=DiagnosticMode.QUICK,
        consent_flags=ConsentFlags(),
    )
    worker_ok.progress_updated.connect(events.append)
    worker_ok.session_finished.connect(finished.append)
    worker_ok.run()
    assert len(events) == 1
    assert len(finished) == 1

    worker_err = DiagnosticWorker(
        orchestrator=_FakeOrchestrator(should_fail=True),
        mode=DiagnosticMode.QUICK,
        consent_flags=ConsentFlags(),
    )
    worker_err.session_failed.connect(failed.append)
    worker_err.run()
    assert failed == ["boom"]


def test_main_window_real_qthread_start_cancel_and_close(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    settings = AppSettings(data_dir=tmp_path)
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.initialize()
    qt_settings = QSettings(str(tmp_path / "ui2.ini"), QSettings.Format.IniFormat)

    win = MainWindow(
        settings=settings,
        orchestrator=_FakeOrchestrator(),
        repository=repo,
        environment=_dummy_env(),
        qt_settings=qt_settings,
    )
    # Consent checkboxes default to False (never auto-enabled)
    assert win.dashboard_view.consent_ip_cb.isChecked() is False
    assert win.dashboard_view.consent_tp_cb.isChecked() is False

    win.start_diagnosis(DiagnosticMode.QUICK, ConsentFlags())
    win.cancel_diagnosis()
    qapp.processEvents()
    win.close()


def test_dashboard_prioritizes_connected_wifi_over_loopback_and_no_ip(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    del qapp
    from isp_diagnostic.domain.models.environment import NetworkInterfaceInfo

    env = EnvironmentInfo(
        platform=PlatformType.MACOS,
        os_version="macOS-26.0.1",
        architecture="arm64",
        app_version="0.1.0",
        active_interfaces=(
            NetworkInterfaceInfo(
                interface_id="lo0",
                name="lo0",
                ipv4_addresses=("127.0.0.1",),
                is_up=True,
                connection_type="loopback",
            ),
            NetworkInterfaceInfo(
                interface_id="anpi0",
                name="anpi0",
                is_up=True,
                connection_type="virtual",
            ),
            NetworkInterfaceInfo(
                interface_id="en3",
                name="en3",
                is_up=True,
                connection_type="unknown",
            ),
            NetworkInterfaceInfo(
                interface_id="en4",
                name="en4",
                is_up=True,
                connection_type="unknown",
            ),
            NetworkInterfaceInfo(
                interface_id="en0",
                name="Wi-Fi (en0)",
                ipv4_addresses=("192.168.0.180",),
                is_up=True,
                is_default=True,
                connection_type="wifi",
            ),
        ),
    )
    settings = AppSettings(data_dir=tmp_path)
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.initialize()
    win = MainWindow(
        settings=settings,
        orchestrator=_FakeOrchestrator(),
        repository=repo,
        environment=env,
        qt_settings=QSettings(str(tmp_path / "ui3.ini"), QSettings.Format.IniFormat),
    )
    text = win.dashboard_view.env_body.text()
    assert "Wi-Fi (en0) (192.168.0.180)" in text
    assert "anpi0" not in text
    win.close()


def test_progress_view_renders_running_completed_and_error_states(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    del qapp
    settings = AppSettings(data_dir=tmp_path)
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.initialize()
    win = MainWindow(
        settings=settings,
        orchestrator=_FakeOrchestrator(),
        repository=repo,
        environment=_dummy_env(),
        qt_settings=QSettings(str(tmp_path / "ui4.ini"), QSettings.Format.IniFormat),
    )

    win.progress_view.reset_for_run("Processing...")
    assert win.progress_view.progress_bar.value() == 0
    assert win.progress_view.meta_label.text() == "Tests: 0 / 0 | Elapsed: 0.0s"

    win._on_progress(
        ProgressEvent(
            diagnostic_id="network_discovery",
            status=TestStatus.INCONCLUSIVE,
            progress_percent=0.0,
            stage="Running network_discovery...",
            timestamp=datetime.now(UTC),
            completed_tests=0,
            total_tests=4,
            elapsed_seconds=0.2,
            is_running=True,
        )
    )
    assert win.progress_view.status_label.text() == "Running network_discovery..."
    assert win.progress_view.meta_label.text() == "Tests: 0 / 4 | Elapsed: 0.2s"
    assert "[RUNNING] network_discovery" in win.progress_view.events_list.item(0).text()

    win._on_progress(
        ProgressEvent(
            diagnostic_id="network_discovery",
            status=TestStatus.SUCCESS,
            progress_percent=25.0,
            stage="Network discovery complete",
            timestamp=datetime.now(UTC),
            completed_tests=1,
            total_tests=4,
            elapsed_seconds=1.5,
            is_running=False,
        )
    )
    assert win.progress_view.progress_bar.value() == 25
    assert win.progress_view.meta_label.text() == "Tests: 1 / 4 | Elapsed: 1.5s"
    assert "[SUCCESS] network_discovery" in win.progress_view.events_list.item(1).text()

    win._on_session_failed("boom")
    assert "boom" in win.progress_view.status_label.text()
    assert win.progress_view.progress_bar.value() == 25
    assert not win.progress_view.cancel_btn.isEnabled()
    assert not win.progress_view._elapsed_timer.isActive()
    win.close()


def test_progress_view_elapsed_timer_starts_stops_and_resets(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    del qapp
    settings = AppSettings(data_dir=tmp_path)
    repo = SqliteSessionRepository(db_path=tmp_path / "history.sqlite3")
    repo.initialize()
    win = MainWindow(
        settings=settings,
        orchestrator=_FakeOrchestrator(),
        repository=repo,
        environment=_dummy_env(),
        qt_settings=QSettings(str(tmp_path / "ui5.ini"), QSettings.Format.IniFormat),
    )

    win.progress_view.reset_for_run("Processing...")
    assert win.progress_view._elapsed_timer.isActive()
    assert win.progress_view.timer_label.text() == "Elapsed Time: 00:00:00"

    win.progress_view.mark_finished("Done")
    assert not win.progress_view._elapsed_timer.isActive()

    win.progress_view.reset_for_run("Processing...")
    assert win.progress_view._elapsed_timer.isActive()
    assert win.progress_view.timer_label.text() == "Elapsed Time: 00:00:00"
    win.progress_view.mark_failed("Error")
    assert not win.progress_view._elapsed_timer.isActive()
    win.close()


def test_diagnostic_worker_accepts_str_mode_and_emits_failure_on_exception(
    qapp: QApplication,
) -> None:
    del qapp
    from isp_diagnostic.ui.workers.diagnostic_worker import DiagnosticWorker

    worker = DiagnosticWorker(
        orchestrator=_FakeOrchestrator(),  # type: ignore[arg-type]
        mode="quick",  # type: ignore[arg-type]
        consent_flags=ConsentFlags(),
    )
    finished: list[DiagnosticSessionResult] = []
    failed: list[str] = []
    worker.session_finished.connect(finished.append)
    worker.session_failed.connect(failed.append)
    worker.run()
    assert len(finished) == 1
    assert failed == []

    class _ExplodingOrchestrator:
        def run_session(self, **_kwargs: object) -> DiagnosticSessionResult:
            raise RuntimeError("boom")

    bad_worker = DiagnosticWorker(
        orchestrator=_ExplodingOrchestrator(),  # type: ignore[arg-type]
        mode=DiagnosticMode.QUICK,
        consent_flags=ConsentFlags(),
    )
    bad_finished: list[DiagnosticSessionResult] = []
    bad_failed: list[str] = []
    bad_worker.session_finished.connect(bad_finished.append)
    bad_worker.session_failed.connect(bad_failed.append)
    bad_worker.run()
    assert bad_finished == []
    assert bad_failed == ["boom"]
