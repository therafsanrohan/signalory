"""SQLite implementation of SessionRepositoryProtocol."""

from datetime import datetime
from pathlib import Path

from isp_diagnostic.app.config import default_data_dir
from isp_diagnostic.application.findings import FindingRecord
from isp_diagnostic.application.history import SessionSummary
from isp_diagnostic.application.orchestrator import DiagnosticSessionResult
from isp_diagnostic.domain.models.diagnostic import TestResult
from isp_diagnostic.domain.models.enums import DiagnosticMode, RunStatus
from isp_diagnostic.infrastructure.storage.database import (
    DEFAULT_BUSY_TIMEOUT_MS,
    open_connection,
)
from isp_diagnostic.infrastructure.storage.migrations import (
    CURRENT_SCHEMA_VERSION,
    apply_migrations,
    get_schema_version,
)
from isp_diagnostic.infrastructure.storage.serialization import (
    deserialize_discovery,
    deserialize_environment,
    deserialize_finding,
    deserialize_json,
    deserialize_test_result,
    parse_datetime,
    serialize_json,
)


class SqliteSessionRepository:
    """Thread-safe, per-operation SQLite repository for diagnostic history."""

    def __init__(
        self,
        db_path: Path | None = None,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ) -> None:
        self._db_path = db_path if db_path is not None else default_data_dir() / "history.sqlite3"
        self._busy_timeout_ms = busy_timeout_ms

    @property
    def db_path(self) -> Path:
        return self._db_path

    def initialize(self) -> int:
        """Create/migrate the SQLite database and return current schema version."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            return apply_migrations(conn)

    def get_schema_version(self) -> int:
        """Return the current schema version."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            return get_schema_version(conn)

    def save_session(self, session: DiagnosticSessionResult) -> None:
        """Atomically persist a session, its results, and its findings."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            apply_migrations(conn)
            conn.execute("BEGIN;")
            try:
                conn.execute(
                    """
                    INSERT INTO diagnostic_sessions (
                        session_id, mode, status, started_at, finished_at, duration_ms,
                        cancelled, app_version, schema_version, environment_json,
                        discovery_json, selected_tests_json, warnings_json, skipped_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        session.session_id,
                        session.mode.value,
                        session.overall_status.value,
                        serialize_json(session.started_at).strip('"'),
                        serialize_json(session.finished_at).strip('"'),
                        session.duration_ms,
                        1 if session.cancelled else 0,
                        session.app_version,
                        CURRENT_SCHEMA_VERSION,
                        serialize_json(session.environment),
                        serialize_json(session.discovery)
                        if session.discovery is not None
                        else None,
                        serialize_json(list(session.results.keys())),
                        serialize_json(list(session.warnings)),
                        serialize_json(session.skipped),
                    ),
                )

                for diag_id, res in session.results.items():
                    conn.execute(
                        """
                        INSERT INTO diagnostic_results (
                            result_id, session_id, diagnostic_id, test_type, status,
                            started_at, finished_at, duration_ms, payload_json,
                            error_code, error_message
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            res.test_id,
                            session.session_id,
                            diag_id,
                            res.test_type,
                            res.status.value,
                            serialize_json(res.started_at).strip('"'),
                            serialize_json(res.finished_at).strip('"')
                            if res.finished_at is not None
                            else None,
                            res.duration_ms,
                            serialize_json(res),
                            res.error_code,
                            res.error_message,
                        ),
                    )

                for finding in session.findings:
                    conn.execute(
                        """
                        INSERT INTO diagnostic_findings (
                            finding_id, session_id, severity, confidence,
                            title, explanation, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            finding.finding_id,
                            session.session_id,
                            finding.severity.value,
                            finding.confidence.value,
                            finding.title,
                            finding.explanation,
                            serialize_json(finding),
                        ),
                    )

                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise

    def get_session(self, session_id: str) -> DiagnosticSessionResult | None:
        """Retrieve a complete DiagnosticSessionResult by ID, or None if missing."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            if get_schema_version(conn) == 0:
                return None
            row = conn.execute(
                "SELECT * FROM diagnostic_sessions WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            if row is None:
                return None

            res_rows = conn.execute(
                "SELECT diagnostic_id, payload_json FROM diagnostic_results "
                "WHERE session_id = ? ORDER BY rowid ASC;",
                (session_id,),
            ).fetchall()
            results = {
                str(r["diagnostic_id"]): deserialize_test_result(str(r["payload_json"]))
                for r in res_rows
            }

            find_rows = conn.execute(
                "SELECT payload_json FROM diagnostic_findings "
                "WHERE session_id = ? ORDER BY id ASC;",
                (session_id,),
            ).fetchall()
            findings = tuple(deserialize_finding(str(r["payload_json"])) for r in find_rows)

            return DiagnosticSessionResult(
                session_id=str(row["session_id"]),
                mode=DiagnosticMode(row["mode"]),
                started_at=parse_datetime(str(row["started_at"])),
                finished_at=parse_datetime(str(row["finished_at"])),
                duration_ms=float(row["duration_ms"]),
                overall_status=RunStatus(row["status"]),
                environment=deserialize_environment(str(row["environment_json"])),
                discovery=deserialize_discovery(
                    str(row["discovery_json"]) if row["discovery_json"] is not None else None
                ),
                results=results,
                findings=findings,
                warnings=tuple(str(w) for w in deserialize_json(str(row["warnings_json"]))),
                skipped={
                    str(k): str(v) for k, v in deserialize_json(str(row["skipped_json"])).items()
                },
                cancelled=bool(row["cancelled"]),
                app_version=str(row["app_version"]),
            )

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
        bounded_limit = max(1, min(limit, 500))
        bounded_offset = max(0, offset)

        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            if get_schema_version(conn) == 0:
                return ()

            status_val = status.value if status is not None else None
            mode_val = mode.value if mode is not None else None
            after_val = serialize_json(started_after).strip('"') if started_after else None
            before_val = serialize_json(started_before).strip('"') if started_before else None

            rows = conn.execute(
                """
                SELECT session_id, mode, status, started_at, finished_at,
                       duration_ms, cancelled, app_version
                FROM diagnostic_sessions
                WHERE (? IS NULL OR status = ?)
                  AND (? IS NULL OR mode = ?)
                  AND (? IS NULL OR started_at >= ?)
                  AND (? IS NULL OR started_at <= ?)
                ORDER BY started_at DESC, session_id ASC
                LIMIT ? OFFSET ?;
                """,
                (
                    status_val,
                    status_val,
                    mode_val,
                    mode_val,
                    after_val,
                    after_val,
                    before_val,
                    before_val,
                    bounded_limit,
                    bounded_offset,
                ),
            ).fetchall()

            return tuple(
                SessionSummary(
                    session_id=str(r["session_id"]),
                    mode=DiagnosticMode(r["mode"]),
                    status=RunStatus(r["status"]),
                    started_at=parse_datetime(str(r["started_at"])),
                    finished_at=parse_datetime(str(r["finished_at"])),
                    duration_ms=float(r["duration_ms"]),
                    cancelled=bool(r["cancelled"]),
                    app_version=str(r["app_version"]),
                )
                for r in rows
            )

    def get_results_for_session(self, session_id: str) -> dict[str, TestResult]:
        """Retrieve all TestResult objects for `session_id`."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            if get_schema_version(conn) == 0:
                return {}
            rows = conn.execute(
                "SELECT diagnostic_id, payload_json FROM diagnostic_results "
                "WHERE session_id = ? ORDER BY rowid ASC;",
                (session_id,),
            ).fetchall()
            return {
                str(r["diagnostic_id"]): deserialize_test_result(str(r["payload_json"]))
                for r in rows
            }

    def get_findings_for_session(self, session_id: str) -> tuple[FindingRecord, ...]:
        """Retrieve all FindingRecord objects for `session_id`."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            if get_schema_version(conn) == 0:
                return ()
            rows = conn.execute(
                "SELECT payload_json FROM diagnostic_findings "
                "WHERE session_id = ? ORDER BY id ASC;",
                (session_id,),
            ).fetchall()
            return tuple(deserialize_finding(str(r["payload_json"])) for r in rows)

    def delete_session(self, session_id: str) -> bool:
        """Delete a single session and its cascaded results/findings."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            if get_schema_version(conn) == 0:
                return False
            conn.execute("BEGIN;")
            try:
                cur = conn.execute(
                    "DELETE FROM diagnostic_sessions WHERE session_id = ?;",
                    (session_id,),
                )
                conn.execute("COMMIT;")
                return cur.rowcount > 0
            except Exception:
                conn.execute("ROLLBACK;")
                raise

    def delete_all_history(self) -> int:
        """Explicitly delete all persisted diagnostic history."""
        with open_connection(self._db_path, busy_timeout_ms=self._busy_timeout_ms) as conn:
            if get_schema_version(conn) == 0:
                return 0
            conn.execute("BEGIN;")
            try:
                cur = conn.execute("DELETE FROM diagnostic_sessions;")
                conn.execute("COMMIT;")
                return int(cur.rowcount)
            except Exception:
                conn.execute("ROLLBACK;")
                raise
