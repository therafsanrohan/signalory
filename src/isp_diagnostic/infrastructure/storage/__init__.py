"""Local SQLite persistence package."""

from isp_diagnostic.infrastructure.storage.migrations import CURRENT_SCHEMA_VERSION
from isp_diagnostic.infrastructure.storage.repository import SqliteSessionRepository

__all__ = ["CURRENT_SCHEMA_VERSION", "SqliteSessionRepository"]
