"""Thread-safe real-time runtime telemetry and GUI watchdog."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from isp_diagnostic.application.orchestrator import ProgressEvent

logger = logging.getLogger("isp_diagnostic")


@dataclass(frozen=True)
class GuiHealthSnapshot:
    status: str  # "responsive" | "delayed" | "unresponsive"
    heartbeat_age_s: float


@dataclass(frozen=True)
class WorkerHealthSnapshot:
    state: str  # "idle" | "active" | "stalled" | "completed" | "failed" | "cancelled"
    thread_id: int | None
    current_task: str | None
    heartbeat_age_s: float | None
    last_progress_age_s: float | None
    elapsed_s: float | None
    error: str | None


@dataclass(frozen=True)
class StorageHealthSnapshot:
    status: str  # "idle" | "saving" | "saved" | "error"
    last_session_id: str | None
    reload_verified: bool | None
    error: str | None


@dataclass(frozen=True)
class ProcessEventRecord:
    command: str
    status: str
    duration_ms: float
    exit_code: int | None
    output_bytes: int
    truncated: bool


@dataclass(frozen=True)
class RuntimeSnapshot:
    gui: GuiHealthSnapshot
    worker: WorkerHealthSnapshot
    storage: StorageHealthSnapshot
    recent_events: tuple[str, ...]
    recent_processes: tuple[ProcessEventRecord, ...]


class RuntimeMonitor:
    """Thread-safe runtime telemetry store using monotonic clocks."""

    def __init__(
        self,
        *,
        gui_delayed_s: float = 2.5,
        gui_unresponsive_s: float = 5.0,
        worker_stalled_s: float = 20.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._lock = threading.RLock()
        self._clock = clock
        self._gui_delayed_s = gui_delayed_s
        self._gui_unresponsive_s = gui_unresponsive_s
        self._worker_stalled_s = worker_stalled_s

        now = self._clock()
        self._last_gui_heartbeat = now

        self._worker_state = "idle"
        self._worker_thread_id: int | None = None
        self._worker_started_at: float | None = None
        self._worker_last_heartbeat: float | None = None
        self._worker_last_progress: float | None = None
        self._worker_current_task: str | None = None
        self._worker_error: str | None = None

        self._storage_status = "idle"
        self._storage_session_id: str | None = None
        self._storage_reload_verified: bool | None = None
        self._storage_error: str | None = None

        self._recent_events: list[str] = []
        self._recent_processes: list[ProcessEventRecord] = []

    def record_gui_heartbeat(self) -> None:
        with self._lock:
            self._last_gui_heartbeat = self._clock()

    def gui_health(self) -> GuiHealthSnapshot:
        with self._lock:
            age = max(0.0, self._clock() - self._last_gui_heartbeat)
            if age >= self._gui_unresponsive_s:
                status = "unresponsive"
            elif age >= self._gui_delayed_s:
                status = "delayed"
            else:
                status = "responsive"
            return GuiHealthSnapshot(status=status, heartbeat_age_s=round(age, 2))

    def worker_started(self, thread_id: int, mode: str) -> None:
        with self._lock:
            now = self._clock()
            self._worker_state = "active"
            self._worker_thread_id = thread_id
            self._worker_started_at = now
            self._worker_last_heartbeat = now
            self._worker_last_progress = now
            self._worker_current_task = f"initializing ({mode})"
            self._worker_error = None
            self._append_event(f"Worker started on thread {thread_id} ({mode})")

    def record_progress_event(self, event: ProgressEvent) -> None:
        with self._lock:
            now = self._clock()
            self._worker_last_heartbeat = now
            self._worker_last_progress = now
            self._worker_current_task = event.diagnostic_id
            state_tag = "RUNNING" if event.is_running else event.status.value.upper()
            self._append_event(
                f"[{state_tag}] {event.diagnostic_id}: {event.stage} ({event.elapsed_seconds:.1f}s)"
            )

    def worker_finished(self, *, cancelled: bool) -> None:
        with self._lock:
            self._worker_last_heartbeat = self._clock()
            self._worker_state = "cancelled" if cancelled else "completed"
            self._worker_current_task = None
            self._append_event(f"Worker {self._worker_state}")

    def worker_failed(self, error: str) -> None:
        with self._lock:
            self._worker_last_heartbeat = self._clock()
            self._worker_state = "failed"
            self._worker_error = error
            self._worker_current_task = None
            self._append_event(f"Worker failed: {error}")

    def worker_health(self) -> WorkerHealthSnapshot:
        with self._lock:
            now = self._clock()
            hb_age = (
                round(max(0.0, now - self._worker_last_heartbeat), 2)
                if self._worker_last_heartbeat is not None
                else None
            )
            prog_age = (
                round(max(0.0, now - self._worker_last_progress), 2)
                if self._worker_last_progress is not None
                else None
            )
            elapsed = (
                round(max(0.0, now - self._worker_started_at), 2)
                if self._worker_started_at is not None
                else None
            )
            state = self._worker_state
            if state == "active" and hb_age is not None and hb_age >= self._worker_stalled_s:
                state = "stalled"
            return WorkerHealthSnapshot(
                state=state,
                thread_id=self._worker_thread_id,
                current_task=self._worker_current_task,
                heartbeat_age_s=hb_age,
                last_progress_age_s=prog_age,
                elapsed_s=elapsed,
                error=self._worker_error,
            )

    def record_process_event(
        self,
        *,
        command: str,
        status: str,
        duration_ms: float,
        exit_code: int | None,
        output_bytes: int,
        truncated: bool,
    ) -> None:
        with self._lock:
            self._recent_processes.append(
                ProcessEventRecord(
                    command=command,
                    status=status,
                    duration_ms=round(duration_ms, 1),
                    exit_code=exit_code,
                    output_bytes=output_bytes,
                    truncated=truncated,
                )
            )
            if len(self._recent_processes) > 20:
                self._recent_processes = self._recent_processes[-20:]

    def record_db_save_start(self, session_id: str) -> None:
        with self._lock:
            self._storage_status = "saving"
            self._storage_session_id = session_id
            self._storage_reload_verified = None
            self._storage_error = None

    def record_db_save_success(self, session_id: str, *, reload_verified: bool) -> None:
        with self._lock:
            self._storage_status = "saved"
            self._storage_session_id = session_id
            self._storage_reload_verified = reload_verified
            self._storage_error = None
            self._append_event(
                f"SQLite saved {session_id} (reload_verified={reload_verified})"
            )

    def record_db_save_error(self, session_id: str, error: str) -> None:
        with self._lock:
            self._storage_status = "error"
            self._storage_session_id = session_id
            self._storage_reload_verified = False
            self._storage_error = error
            self._append_event(f"SQLite error for {session_id}: {error}")

    def snapshot(self) -> RuntimeSnapshot:
        with self._lock:
            return RuntimeSnapshot(
                gui=self.gui_health(),
                worker=self.worker_health(),
                storage=StorageHealthSnapshot(
                    status=self._storage_status,
                    last_session_id=self._storage_session_id,
                    reload_verified=self._storage_reload_verified,
                    error=self._storage_error,
                ),
                recent_events=tuple(self._recent_events),
                recent_processes=tuple(self._recent_processes),
            )

    def _append_event(self, text: str) -> None:
        self._recent_events.append(text)
        if len(self._recent_events) > 30:
            self._recent_events = self._recent_events[-30:]


class GuiWatchdog:
    """Independent daemon thread that detects stalled GUI event-loop heartbeats."""

    def __init__(
        self,
        monitor: RuntimeMonitor,
        *,
        interval_s: float = 1.0,
        on_unresponsive: Callable[[GuiHealthSnapshot], None] | None = None,
    ) -> None:
        self._monitor = monitor
        self._interval_s = interval_s
        self._on_unresponsive = on_unresponsive
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="SignaloryGuiWatchdog",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout_s: float = 1.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout_s)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.wait(self._interval_s):
            health = self._monitor.gui_health()
            if health.status == "unresponsive":
                logger.warning(
                    "GUI event-loop heartbeat stalled (age=%.2fs)",
                    health.heartbeat_age_s,
                )
                if self._on_unresponsive is not None:
                    self._on_unresponsive(health)
