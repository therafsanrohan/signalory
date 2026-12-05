"""Dashboard view: mode selection, consent, environment, and primary action."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from isp_diagnostic.application.history import SessionSummary
from isp_diagnostic.domain.models.diagnostic import ConsentFlags
from isp_diagnostic.domain.models.enums import DiagnosticMode
from isp_diagnostic.domain.models.environment import EnvironmentInfo


class DashboardView(QWidget):
    """Primary landing view for starting diagnostics and reviewing environment."""

    start_requested = Signal(object, object)  # (DiagnosticMode, ConsentFlags)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.title_label = QLabel()
        self.title_label.setStyleSheet("font-size: 20px; font-weight: 700;")
        self.subtitle_label = QLabel()
        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)

        # Mode & Start Card
        action_card = QFrame()
        action_card.setObjectName("Card")
        action_layout = QVBoxLayout(action_card)
        self.mode_label = QLabel()
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("", DiagnosticMode.QUICK)
        self.mode_combo.addItem("", DiagnosticMode.FULL)

        self.consent_header = QLabel()
        self.consent_header.setStyleSheet("font-weight: 600; margin-top: 6px;")
        self.consent_ip_cb = QCheckBox()
        self.consent_tp_cb = QCheckBox()

        btn_row = QHBoxLayout()
        self.start_btn = QPushButton()
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.clicked.connect(self._emit_start)
        btn_row.addWidget(self.start_btn)
        btn_row.addStretch(1)

        action_layout.addWidget(self.mode_label)
        action_layout.addWidget(self.mode_combo)
        action_layout.addWidget(self.consent_header)
        action_layout.addWidget(self.consent_ip_cb)
        action_layout.addWidget(self.consent_tp_cb)
        action_layout.addLayout(btn_row)
        layout.addWidget(action_card)

        # Environment Card
        env_card = QFrame()
        env_card.setObjectName("Card")
        env_layout = QVBoxLayout(env_card)
        self.env_header = QLabel()
        self.env_header.setStyleSheet("font-weight: 600;")
        self.env_body = QLabel()
        self.env_body.setWordWrap(True)
        env_layout.addWidget(self.env_header)
        env_layout.addWidget(self.env_body)
        layout.addWidget(env_card)

        # Previous Session Card
        prev_card = QFrame()
        prev_card.setObjectName("Card")
        prev_layout = QVBoxLayout(prev_card)
        self.prev_header = QLabel()
        self.prev_header.setStyleSheet("font-weight: 600;")
        self.prev_body = QLabel()
        self.prev_body.setWordWrap(True)
        prev_layout.addWidget(self.prev_header)
        prev_layout.addWidget(self.prev_body)
        layout.addWidget(prev_card)

        layout.addStretch(1)

    def _emit_start(self) -> None:
        mode = self.mode_combo.currentData()
        consent = ConsentFlags(
            external_ip_lookup=self.consent_ip_cb.isChecked(),
            throughput_test=self.consent_tp_cb.isChecked(),
        )
        self.start_requested.emit(mode, consent)

    def set_running(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)

    def set_environment(self, env: EnvironmentInfo, unavailable_text: str) -> None:
        from isp_diagnostic.domain.models.environment import NetworkInterfaceInfo

        def _sort_key(iface: NetworkInterfaceInfo) -> tuple[int, int, int]:
            has_ip = 1 if (iface.ipv4_addresses or iface.ipv6_addresses) else 0
            non_virt = 1 if iface.connection_type not in {"loopback", "virtual"} else 0
            return (1 if iface.is_default else 0, non_virt, has_ip)

        ordered = sorted(
            (i for i in env.active_interfaces if i.is_up),
            key=_sort_key,
            reverse=True,
        )
        with_ips = [i for i in ordered if i.ipv4_addresses or i.ipv6_addresses]
        display_ifaces = with_ips if with_ips else ordered
        active = [
            f"{i.name} ({', '.join(i.ipv4_addresses or i.ipv6_addresses) or 'no IP'})"
            for i in display_ifaces
        ]
        if not active:
            self.env_body.setText(f"{env.platform.value} ({env.architecture}) — {unavailable_text}")
            return
        vpn_note = " | VPN detected" if env.vpn_detected else ""
        self.env_body.setText(
            f"{env.platform.value} ({env.architecture}){vpn_note}\n" + "\n".join(active[:4])
        )

    def set_last_session(self, summary: SessionSummary | None, empty_text: str) -> None:
        if summary is None:
            self.prev_body.setText(empty_text)
            return
        self.prev_body.setText(
            f"{summary.started_at.strftime('%Y-%m-%d %H:%M:%S UTC')} | "
            f"{summary.mode.value} | {summary.status.value} ({summary.duration_ms:.0f} ms)"
        )

    def apply_strings(self, s: dict[str, str]) -> None:
        self.title_label.setText(s["app_title"])
        self.subtitle_label.setText(s["dash_subtitle"])
        self.mode_label.setText(s["dash_mode_label"])
        self.mode_combo.setItemText(0, s["mode_quick"])
        self.mode_combo.setItemText(1, s["mode_full"])
        self.consent_header.setText(s["consent_header"])
        self.consent_ip_cb.setText(s["consent_ip"])
        self.consent_tp_cb.setText(s["consent_tp"])
        self.start_btn.setText(s["start_btn"])
        self.env_header.setText(s["env_header"])
        self.prev_header.setText(s["prev_header"])
