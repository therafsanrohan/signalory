"""Versioned, transactional SQLite schema migrations."""

import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime

CURRENT_SCHEMA_VERSION = 1

_SCHEMA_V1_SQL = """
CREATE TABLE IF NOT EXISTS diagnostic_sessions (
    session_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    cancelled INTEGER NOT NULL,
    app_version TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    environment_json TEXT NOT NULL,
    discovery_json TEXT,
    selected_tests_json TEXT NOT NULL,
    warnings_json TEXT NOT NULL,
    skipped_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_started_at
    ON diagnostic_sessions (started_at DESC, session_id ASC);
CREATE INDEX IF NOT EXISTS idx_sessions_status
    ON diagnostic_sessions (status);
CREATE INDEX IF NOT EXISTS idx_sessions_mode
    ON diagnostic_sessions (mode);

CREATE TABLE IF NOT EXISTS diagnostic_results (
    result_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES diagnostic_sessions(session_id) ON DELETE CASCADE,
    diagnostic_id TEXT NOT NULL,
    test_type TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms REAL,
    payload_json TEXT NOT NULL,
    error_code TEXT,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_results_session_id
    ON diagnostic_results (session_id);

CREATE TABLE IF NOT EXISTS diagnostic_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES diagnostic_sessions(session_id) ON DELETE CASCADE,
    severity TEXT NOT NULL,
    confidence TEXT NOT NULL,
    title TEXT NOT NULL,
    explanation TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_findings_session_id
    ON diagnostic_findings (session_id);
"""


def _migrate_to_v1(conn: sqlite3.Connection) -> None:
    for statement in _SCHEMA_V1_SQL.split(";"):
        stmt = statement.strip()
        if stmt:
            conn.execute(stmt)


_MIGRATIONS: tuple[tuple[int, str, Callable[[sqlite3.Connection], None]], ...] = (
    (1, "Initial normalized schema for sessions, results, and findings", _migrate_to_v1),
)


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied schema version, or 0 if uninitialized."""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations';"
    ).fetchone()
    if row is None:
        return 0
    ver_row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations;"
    ).fetchone()
    return int(ver_row["v"]) if ver_row is not None else 0


def apply_migrations(conn: sqlite3.Connection) -> int:
    """Apply pending schema migrations transactionally and return current version."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL,
            description TEXT NOT NULL
        );
        """
    )
    current = get_schema_version(conn)

    for version, description, fn in _MIGRATIONS:
        if version <= current:
            continue
        conn.execute("BEGIN;")
        try:
            fn(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, applied_at, description) "
                "VALUES (?, ?, ?);",
                (version, datetime.now(UTC).isoformat(), description),
            )
            conn.execute("COMMIT;")
            current = version
        except Exception:
            conn.execute("ROLLBACK;")
            raise

    return current
