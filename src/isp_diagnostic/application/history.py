"""Application-level history repository protocol and summary model."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from isp_diagnostic.application.findings import FindingRecord
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.domain.models.diagnostic import TestResult
from isp_diagnostic.domain.models.enums import DiagnosticMode, RunStatus


@dataclass(frozen=True)
class SessionSummary:
    """Lightweight summary of a persisted diagnostic session."""

    session_id: str
    mode: DiagnosticMode
    status: RunStatus
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    cancelled: bool
    app_version: str


@runtime_checkable
class SessionRepositoryProtocol(Protocol):
    """Storage-agnostic interface for local diagnostic session persistence."""

    def initialize(self) -> int:
        """Initialize storage and return the current schema version."""
        ...

    def get_schema_version(self) -> int:
        """Return the current schema version."""
        ...

    def save_session(self, session: DiagnosticSessionResult) -> None:
        """Atomically persist a diagnostic session, its results, and findings."""
        ...

    def get_session(self, session_id: str) -> DiagnosticSessionResult | None:
        """Retrieve a complete diagnostic session by ID, or None if not found."""
        ...

    def list_sessions(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: RunStatus | None = None,
        mode: DiagnosticMode | None = None,
        started_after: datetime | None = None,
        started_before: datetime | None = None,
    ) -> tuple[SessionSummary, ...]:
        """List persisted sessions with stable ordering, filtering, and pagination."""
        ...

    def get_results_for_session(self, session_id: str) -> dict[str, TestResult]:
        """Retrieve all persisted TestResult records for a session."""
        ...

    def get_findings_for_session(self, session_id: str) -> tuple[FindingRecord, ...]:
        """Retrieve all persisted FindingRecord items for a session."""
        ...

    def delete_session(self, session_id: str) -> bool:
        """Delete a single session and its associated results/findings."""
        ...

    def delete_all_history(self) -> int:
        """Explicitly delete all persisted diagnostic history; return deleted count."""
        ...
