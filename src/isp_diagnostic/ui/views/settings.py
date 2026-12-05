"""Settings view: language, privacy info, and confirmed history deletion."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic import __version__


class SettingsView(QWidget):
    """Application settings and privacy controls."""

    language_changed = Signal(str)
    clear_history_confirmed = Signal()

    def __init__(self, *, initial_language: str = "en", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._confirm_title = "Confirm History Deletion"
        self._confirm_body = "Are you sure you want to delete all saved diagnostic sessions?"
        self._build_ui(initial_language)

    def _build_ui(self, initial_language: str) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.header_label = QLabel()
        self.header_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        layout.addWidget(self.header_label)

        lang_card = QFrame()
        lang_card.setObjectName("Card")
        lang_layout = QVBoxLayout(lang_card)
        self.lang_label = QLabel()
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("English", "en")
        self.lang_combo.addItem("বাংলা", "bn")
        self.lang_combo.setCurrentIndex(0 if initial_language == "en" else 1)
        self.lang_combo.currentIndexChanged.connect(self._on_lang_changed)
        lang_layout.addWidget(self.lang_label)
        lang_layout.addWidget(self.lang_combo)
        layout.addWidget(lang_card)

        privacy_card = QFrame()
        privacy_card.setObjectName("Card")
        privacy_layout = QVBoxLayout(privacy_card)
        self.privacy_label = QLabel()
        self.privacy_label.setWordWrap(True)
        self.clear_btn = QPushButton()
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.clicked.connect(self._confirm_clear)
        privacy_layout.addWidget(self.privacy_label)
        privacy_layout.addWidget(self.clear_btn)
        layout.addWidget(privacy_card)

        self.version_label = QLabel()
        layout.addWidget(self.version_label)
        layout.addStretch(1)

    def _on_lang_changed(self) -> None:
        self.language_changed.emit(str(self.lang_combo.currentData()))

    def _confirm_clear(self) -> None:
        reply = QMessageBox.question(
            self,
            self._confirm_title,
            self._confirm_body,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.clear_history_confirmed.emit()

    def apply_strings(self, s: dict[str, str]) -> None:
        self._confirm_title = s["settings_clear_confirm_title"]
        self._confirm_body = s["settings_clear_confirm_body"]
        self.header_label.setText(s["settings_header"])
        self.lang_label.setText(s["settings_lang"])
        self.privacy_label.setText(s["settings_privacy_info"])
        self.clear_btn.setText(s["settings_clear_history"])
        self.version_label.setText(f"{s['settings_version']}: {__version__}")
