"""Deterministic tests for RuntimeMonitor and GuiWatchdog."""

from datetime import UTC, datetime

from isp_diagnostic.application.orchestrator import ProgressEvent
from isp_diagnostic.application.runtime_monitor import GuiWatchdog, RuntimeMonitor
from isp_diagnostic.domain.models.enums import TestStatus


class _FakeClock:
    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_gui_heartbeat_detects_delayed_unresponsive_and_recovery() -> None:
    clock = _FakeClock()
    monitor = RuntimeMonitor(gui_delayed_s=2.0, gui_unresponsive_s=5.0, clock=clock)

    assert monitor.gui_health().status == "responsive"
    clock.advance(2.5)
    assert monitor.gui_health().status == "delayed"
    clock.advance(3.0)
    assert monitor.gui_health().status == "unresponsive"

    monitor.record_gui_heartbeat()
    assert monitor.gui_health().status == "responsive"
    assert monitor.gui_health().heartbeat_age_s == 0.0


def test_worker_stall_and_progress_event_age() -> None:
    clock = _FakeClock()
    monitor = RuntimeMonitor(worker_stalled_s=10.0, clock=clock)

    monitor.worker_started(thread_id=1234, mode="quick")
    assert monitor.worker_health().state == "active"

    clock.advance(11.0)
    assert monitor.worker_health().state == "stalled"
    assert monitor.worker_health().last_progress_age_s == 11.0

    monitor.record_progress_event(
        ProgressEvent(
            diagnostic_id="gateway_reachability",
            status=TestStatus.SUCCESS,
            progress_percent=50.0,
            stage="Completed gateway_reachability",
            timestamp=datetime.now(UTC),
            completed_tests=1,
            total_tests=2,
            elapsed_seconds=11.0,
        )
    )
    assert monitor.worker_health().state == "active"
    assert monitor.worker_health().last_progress_age_s == 0.0

    monitor.worker_finished(cancelled=False)
    assert monitor.worker_health().state == "completed"


def test_storage_failure_and_recovery() -> None:
    clock = _FakeClock()
    monitor = RuntimeMonitor(clock=clock)

    monitor.record_db_save_start("sess-1")
    assert monitor.snapshot().storage.status == "saving"

    monitor.record_db_save_error("sess-1", "disk full")
    snap = monitor.snapshot()
    assert snap.storage.status == "error"
    assert snap.storage.reload_verified is False
    assert snap.storage.error == "disk full"

    monitor.record_db_save_success("sess-1", reload_verified=True)
    snap = monitor.snapshot()
    assert snap.storage.status == "saved"
    assert snap.storage.reload_verified is True
    assert snap.storage.error is None


def test_gui_watchdog_invokes_callback_when_unresponsive() -> None:
    clock = _FakeClock()
    monitor = RuntimeMonitor(gui_delayed_s=1.0, gui_unresponsive_s=2.0, clock=clock)
    clock.advance(3.0)

    alerts = []
    watchdog = GuiWatchdog(monitor, interval_s=0.05, on_unresponsive=alerts.append)
    watchdog.start()
    import time

    time.sleep(0.15)
    watchdog.stop()
    assert len(alerts) >= 1
    assert alerts[0].status == "unresponsive"
