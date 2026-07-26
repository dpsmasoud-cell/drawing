"""
Dashboard view - top-level overview of Tekla connection, current model,
selected assembly, drawing status and recent drawings.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.logger import get_logger
from tekla.tekla_connection import TeklaConnection, TeklaStatus


log = get_logger("gui.dashboard")


class _StatCard(QFrame):
    """Small KPI card with title + value."""

    def __init__(
        self,
        title: str,
        value: str = "—",
        accent: str = "default",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)

        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("CardTitle")
        layout.addWidget(self.title_label)

        self.value_label = QLabel(value)
        if accent == "accent":
            self.value_label.setObjectName("CardAccent")
        elif accent == "warning":
            self.value_label.setObjectName("CardWarning")
        elif accent == "error":
            self.value_label.setObjectName("CardError")
        else:
            self.value_label.setObjectName("CardValue")
        layout.addWidget(self.value_label)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class _StatusPill(QLabel):
    """Compact colored status indicator (dot + text)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._set_state(TeklaStatus.UNKNOWN)

    def _set_state(self, status: TeklaStatus) -> None:
        icons = {
            TeklaStatus.CONNECTED: ("🟢", "Connected", "#00d4aa"),
            TeklaStatus.DISCONNECTED: ("🔴", "Disconnected", "#ef4444"),
            TeklaStatus.UNKNOWN: ("⚪", "Unknown", "#9ca3af"),
        }
        icon, text, color = icons[status]
        self.setText(f"{icon}  {text}")
        self.setStyleSheet(f"color:{color}; font-weight:600;")


class Dashboard(QWidget):
    """Landing view shown when the app starts."""

    request_refresh = Signal()

    def __init__(
        self,
        connection: TeklaConnection,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.connection = connection
        self._build_ui()
        self.refresh()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(16)

        # Greeting
        title = QLabel("Dashboard")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        root.addWidget(title)

        subtitle = QLabel(
            "Tekla Smart Drawing Automation Engine — overview of your model, "
            "selected assembly and drawing pipeline."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        # Status row
        status_row = QHBoxLayout()
        status_row.setSpacing(12)

        status_label = QLabel("Tekla Status")
        status_label.setStyleSheet("color:#9ca3af; font-weight:600;")
        status_row.addWidget(status_label)

        self.status_pill = _StatusPill()
        status_row.addWidget(self.status_pill)
        status_row.addStretch()

        self.check_btn = QPushButton("Check Connection")
        self.check_btn.setObjectName("PrimaryButton")
        self.check_btn.setCursor(Qt.PointingHandCursor)
        self.check_btn.clicked.connect(self._on_check_connection)
        status_row.addWidget(self.check_btn)

        self.reconnect_btn = QPushButton("Reconnect")
        self.reconnect_btn.setObjectName("GhostButton")
        self.reconnect_btn.setCursor(Qt.PointingHandCursor)
        self.reconnect_btn.clicked.connect(self._on_reconnect)
        status_row.addWidget(self.reconnect_btn)

        root.addLayout(status_row)

        # KPI grid
        grid = QGridLayout()
        grid.setSpacing(14)

        self.card_tekla_version = _StatCard("Tekla Version")
        self.card_model_path = _StatCard("Current Model")
        self.card_selected = _StatCard("Selected Assembly")
        self.card_assembly_type = _StatCard("Assembly Type")
        self.card_parts = _StatCard("Parts")
        self.card_bolts = _StatCard("Bolts")
        self.card_drawing_status = _StatCard("Drawing Status")
        self.card_recent = _StatCard("Recent Drawings")

        cards = [
            self.card_tekla_version,
            self.card_model_path,
            self.card_selected,
            self.card_assembly_type,
            self.card_parts,
            self.card_bolts,
            self.card_drawing_status,
            self.card_recent,
        ]
        for i, card in enumerate(cards):
            grid.addWidget(card, i // 4, i % 4)

        root.addLayout(grid)
        root.addStretch()

        # Footer
        footer = QLabel(
            f"© {datetime.now().year}  TSDAE — Tekla Smart Drawing Automation Engine  •  v1.0.0"
        )
        footer.setStyleSheet("color:#6b7280; font-size:11px;")
        footer.setAlignment(Qt.AlignCenter)
        root.addWidget(footer)

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        info = self.connection.info
        self.status_pill._set_state(info.status)

        self.card_tekla_version.set_value(info.version or "—")
        self.card_model_path.set_value(info.model_path or "—")
        if info.is_mock:
            self.card_tekla_version.set_value(info.version + "  (Mock)")

        # Selected assembly info will be filled in by external controllers
        self.card_selected.set_value("—")
        self.card_assembly_type.set_value("—")
        self.card_parts.set_value("—")
        self.card_bolts.set_value("—")
        self.card_drawing_status.set_value("Idle")
        self.card_recent.set_value("0")

    def update_selected_assembly(
        self,
        position: str,
        assembly_type: str,
        parts: int,
        bolts: int,
    ) -> None:
        self.card_selected.set_value(position or "—")
        self.card_assembly_type.set_value(assembly_type or "—")
        self.card_parts.set_value(str(parts) if parts else "—")
        self.card_bolts.set_value(str(bolts) if bolts else "—")

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _on_check_connection(self) -> None:
        log.info("Manual connection check requested")
        self.connection.check_connection()
        self.refresh()
        self.request_refresh.emit()

    def _on_reconnect(self) -> None:
        log.info("Manual reconnect requested")
        self.connection.connect()
        self.refresh()
        self.request_refresh.emit()
