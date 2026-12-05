"""SQLite connection management with per-operation lifecycle and foreign keys."""

import os
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DEFAULT_BUSY_TIMEOUT_MS = 5000


def ensure_secure_storage_dir(db_path: Path) -> None:
    """Create parent directory for `db_path` with restrictive permissions on POSIX."""
    parent = db_path.parent
    parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass


@contextmanager
def open_connection(
    db_path: Path,
    *,
    busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
) -> Iterator[sqlite3.Connection]:
    """Open a thread-local SQLite connection with foreign keys and busy timeout enabled."""
    ensure_secure_storage_dir(db_path)
    conn = sqlite3.connect(
        str(db_path),
        timeout=busy_timeout_ms / 1000.0,
        isolation_level=None,  # Explicit transaction control via `BEGIN` / `COMMIT` / `ROLLBACK`
    )
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)};")
        conn.execute("PRAGMA journal_mode = WAL;")
        yield conn
    finally:
        conn.close()
