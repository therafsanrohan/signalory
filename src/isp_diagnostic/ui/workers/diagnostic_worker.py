"""Non-blocking Qt worker for running DiagnosticOrchestrator off the UI thread."""

import logging

from PySide6.QtCore import QObject, Signal, Slot

from isp_diagnostic.application.cancellation import ThreadSafeCancellationToken
from isp_diagnostic.application.orchestrator import (
    DiagnosticOrchestrator,
    DiagnosticSessionResult,
    ProgressEvent,
)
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
    ) -> None:
        super().__init__()
        self._orchestrator = orchestrator
        self._mode = mode
        self._consent_flags = consent_flags
        self._wan_evidence = wan_evidence
        self._cancel_token = ThreadSafeCancellationToken()

    def cancel(self) -> None:
        """Request cooperative cancellation of the active session."""
        self._cancel_token.cancel()

    @Slot()
    def run(self) -> None:
        """Run the diagnostic session and emit completion or error signals."""
        logger = logging.getLogger("isp_diagnostic")
        logger.info("DiagnosticWorker starting session (mode=%s)", self._mode.value)
        try:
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
            self.session_finished.emit(result)
        except Exception as exc:
            logger.exception("DiagnosticWorker failed with unhandled exception")
            self.session_failed.emit(str(exc))

    def _on_progress(self, event: ProgressEvent) -> None:
        self.progress_updated.emit(event)
