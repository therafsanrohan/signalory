"""Composition root for the Signalory PySide6 desktop application."""

import sys

from PySide6.QtWidgets import QApplication

from isp_diagnostic import __app_name__, __version__
from isp_diagnostic.app.config import AppSettings
from isp_diagnostic.application.orchestrator import DiagnosticOrchestrator
from isp_diagnostic.domain.models.environment import EnvironmentInfo
from isp_diagnostic.infrastructure.storage import SqliteSessionRepository
from isp_diagnostic.ui.main_window import MainWindow


def run_desktop_app(
    *,
    settings: AppSettings,
    environment: EnvironmentInfo,
    argv: list[str] | None = None,
) -> int:
    """Initialize composition root dependencies and launch the Qt event loop."""
    app = QApplication(sys.argv if argv is None else ["isp-diagnostic", *argv])
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)

    repository = SqliteSessionRepository(db_path=settings.data_dir / "history.sqlite3")
    repository.initialize()
    orchestrator = DiagnosticOrchestrator(settings=settings)

    window = MainWindow(
        settings=settings,
        orchestrator=orchestrator,
        repository=repository,
        environment=environment,
    )
    window.show()
    return int(app.exec())
