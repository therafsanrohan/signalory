"""History view backed by SessionRepositoryProtocol."""

from collections.abc import Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic.application.history import SessionSummary


class HistoryView(QWidget):
    """Displays persisted diagnostic sessions and emits open/refresh requests."""

    refresh_requested = Signal()
    open_session_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_text = ""
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        self.header_label = QLabel()
        self.header_label.setStyleSheet("font-size: 15px; font-weight: 600;")

        btn_row = QHBoxLayout()
        self.refresh_btn = QPushButton()
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)
        self.open_btn = QPushButton()
        self.open_btn.setObjectName("PrimaryButton")
        self.open_btn.clicked.connect(self._emit_open_selected)
        btn_row.addWidget(self.refresh_btn)
        btn_row.addWidget(self.open_btn)
        btn_row.addStretch(1)

        self.status_label = QLabel()
        self.sessions_list = QListWidget()
        self.sessions_list.itemDoubleClicked.connect(self._emit_open_item)

        layout.addWidget(self.header_label)
        layout.addLayout(btn_row)
        layout.addWidget(self.status_label)
        layout.addWidget(self.sessions_list)

    def set_sessions(self, sessions: Sequence[SessionSummary]) -> None:
        self.sessions_list.clear()
        if not sessions:
            self.status_label.setText(self._empty_text)
            return
        self.status_label.clear()
        for item in sessions:
            row = QListWidgetItem(
                f"{item.started_at.strftime('%Y-%m-%d %H:%M:%S UTC')} | "
                f"{item.mode.value} | {item.status.value} | {item.session_id}"
            )
            row.setData(256, item.session_id)
            self.sessions_list.addItem(row)

    def set_error(self, message: str) -> None:
        self.status_label.setText(message)

    def _emit_open_selected(self) -> None:
        self._emit_open_item(self.sessions_list.currentItem())

    def _emit_open_item(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        session_id = item.data(256)
        if isinstance(session_id, str):
            self.open_session_requested.emit(session_id)

    def apply_strings(self, s: dict[str, str]) -> None:
        self._empty_text = s["history_empty"]
        self.header_label.setText(s["history_header"])
        self.refresh_btn.setText(s["history_refresh"])
        self.open_btn.setText(s["history_open"])
        if self.sessions_list.count() == 0:
            self.status_label.setText(self._empty_text)
