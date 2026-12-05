"""UI views package."""

from isp_diagnostic.ui.views.dashboard import DashboardView
from isp_diagnostic.ui.views.diagnostic_progress import ProgressView
from isp_diagnostic.ui.views.history import HistoryView
from isp_diagnostic.ui.views.results import ResultsView
from isp_diagnostic.ui.views.settings import SettingsView

__all__ = [
    "DashboardView",
    "HistoryView",
    "ProgressView",
    "ResultsView",
    "SettingsView",
]
