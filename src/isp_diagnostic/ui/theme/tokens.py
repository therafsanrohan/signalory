"""Centralized light-mode theme tokens and Qt stylesheet."""

BG_PRIMARY = "#F8FAFC"
BG_SURFACE = "#FFFFFF"
BG_SIDEBAR = "#F1F5F9"
BORDER_SUBTLE = "#E2E8F0"
TEXT_PRIMARY = "#0F172A"
TEXT_SECONDARY = "#475569"
ACCENT_PRIMARY = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
DANGER_BG = "#DC2626"

STATUS_COLORS: dict[str, str] = {
    "success": "#15803D",
    "warning": "#B45309",
    "failed": "#B91C1C",
    "skipped": "#64748B",
    "unsupported": "#64748B",
    "cancelled": "#64748B",
    "inconclusive": "#B45309",
}


def build_light_stylesheet() -> str:
    """Return a clean, restrained light-mode QSS stylesheet."""
    return f"""
    QMainWindow, QWidget {{
        background-color: {BG_PRIMARY};
        color: {TEXT_PRIMARY};
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans Bengali", sans-serif;
        font-size: 13px;
    }}
    QFrame#Card {{
        background-color: {BG_SURFACE};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 8px;
        padding: 12px;
    }}
    QListWidget#Sidebar {{
        background-color: {BG_SIDEBAR};
        border-right: 1px solid {BORDER_SUBTLE};
        padding: 8px;
        outline: none;
    }}
    QListWidget#Sidebar::item {{
        padding: 10px 12px;
        border-radius: 6px;
        margin-bottom: 4px;
    }}
    QListWidget#Sidebar::item:selected {{
        background-color: {ACCENT_PRIMARY};
        color: #FFFFFF;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton {{
        background-color: {ACCENT_PRIMARY};
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        padding: 8px 16px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {ACCENT_HOVER};
    }}
    QPushButton#PrimaryButton:disabled {{
        background-color: #94A3B8;
    }}
    QPushButton#DangerButton {{
        background-color: {DANGER_BG};
        color: #FFFFFF;
        border: none;
        border-radius: 6px;
        padding: 8px 14px;
        font-weight: 600;
    }}
    QProgressBar {{
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 4px;
        text-align: center;
        height: 18px;
        background-color: {BG_SURFACE};
    }}
    QProgressBar::chunk {{
        background-color: {ACCENT_PRIMARY};
        border-radius: 3px;
    }}
    """
