"""Non-blocking Qt worker for running DiagnosticOrchestrator off the UI thread."""

import logging
import threading

from PySide6.QtCore import QObject, Signal, Slot

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.application.orchestrator import (
    DiagnosticOrchestrator,
    DiagnosticSessionResult,
    ProgressEvent,
)
from isp_diagnostic.application.runtime_monitor import RuntimeMonitor
from isp_diagnostic.diagnostics.isp import WanIpEvidence
from isp_diagnostic.domain.models.diagnostic import ConsentFlags
from isp_diagnostic.domain.models.enums import DiagnosticMode


class DiagnosticWorker(QObject):
    """Executes a diagnostic session on a background QThread."""

    progress_updated = Signal(object)
    session_finished = Signal(object)
    session_failed = Signal(str)

    def __init__(
        self,
        *,
        orchestrator: DiagnosticOrchestrator,
        mode: DiagnosticMode,
        consent_flags: ConsentFlags,
        wan_evidence: WanIpEvidence | None = None,
        runtime_monitor: RuntimeMonitor | None = None,
    ) -> None:
        super().__init__()
        self._orchestrator = orchestrator
        self._mode = DiagnosticMode(mode)
        self._consent_flags = consent_flags
        self._wan_evidence = wan_evidence
        self._runtime_monitor = runtime_monitor
        self._cancel_token = ThreadSafeCancellationToken()

    def cancel(self) -> None:
        """Request cooperative cancellation of the active session."""
        self._cancel_token.cancel()

    @Slot()
    def run(self) -> None:
        """Run the diagnostic session and emit completion or error signals."""
        logger = logging.getLogger("isp_diagnostic")
        try:
            logger.info("DiagnosticWorker starting session (mode=%s)", self._mode.value)
            if self._runtime_monitor is not None:
                self._runtime_monitor.worker_started(
                    threading.get_ident(),
                    self._mode.value,
                )
            result: DiagnosticSessionResult = self._orchestrator.run_session(
                mode=self._mode,
                consent_flags=self._consent_flags,
                wan_evidence=self._wan_evidence,
                cancel_token=self._cancel_token,
                on_progress=self._on_progress,
            )
            logger.info(
                "DiagnosticWorker finished session %s (status=%s, results=%d, findings=%d)",
                result.session_id,
                result.overall_status.value,
                len(result.results),
                len(result.findings),
            )
            if self._runtime_monitor is not None:
                self._runtime_monitor.worker_finished(cancelled=result.cancelled)
            self.session_finished.emit(result)
        except Exception as exc:
            logger.exception("DiagnosticWorker failed with unhandled exception")
            if self._runtime_monitor is not None:
                self._runtime_monitor.worker_failed(str(exc))
            self.session_failed.emit(str(exc))

    def _on_progress(self, event: ProgressEvent) -> None:
        if self._runtime_monitor is not None:
            self._runtime_monitor.record_progress_event(event)
        self.progress_updated.emit(event)
