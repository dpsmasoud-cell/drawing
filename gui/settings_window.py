"""
Settings window - lets the user edit app_config.json values such as
Tekla DLL path, default templates, paper / scale defaults and logging level.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.config import get_config_manager
from core.logger import get_logger

log = get_logger("gui.settings")


class SettingsWindow(QWidget):
    """Standalone settings panel (also embeddable in the main stack)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.cfg = get_config_manager()
        self._build_ui()
        self._load_values()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(14)

        title = QLabel("Settings")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        root.addWidget(title)

        subtitle = QLabel(
            "Configure Tekla runtime path, default templates, drawing defaults "
            "and logging behavior."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        # --- Tekla group ---
        tekla_group = QGroupBox("Tekla Structures")
        tekla_form = QFormLayout(tekla_group)
        tekla_form.setSpacing(10)

        self.dll_path = QLineEdit()
        self.dll_path.setPlaceholderText("C:\\Program Files\\Tekla Structures\\2024.0\\bin")
        dll_row = QHBoxLayout()
        dll_row.addWidget(self.dll_path, 1)
        browse_dll = QPushButton("Browse...")
        browse_dll.clicked.connect(lambda: self._browse_dir(self.dll_path))
        dll_row.addWidget(browse_dll)
        dll_wrap = QWidget()
        dll_wrap.setLayout(dll_row)
        tekla_form.addRow("DLL Path:", dll_wrap)

        self.use_mock = QComboBox()
        self.use_mock.addItems(["true", "false"])
        tekla_form.addRow("Use Mock when unavailable:", self.use_mock)

        self.timeout = QSpinBox()
        self.timeout.setRange(1, 120)
        self.timeout.setSuffix(" s")
        tekla_form.addRow("Connection Timeout:", self.timeout)

        root.addWidget(tekla_group)

        # --- Templates group ---
        tpl_group = QGroupBox("Templates")
        tpl_form = QFormLayout(tpl_group)
        tpl_form.setSpacing(10)

        self.asm_tpl = QLineEdit()
        asm_row = QHBoxLayout()
        asm_row.addWidget(self.asm_tpl, 1)
        browse_asm = QPushButton("Browse...")
        browse_asm.clicked.connect(lambda: self._browse_file(self.asm_tpl, "Tekla Templates (*.tpl)"))
        asm_row.addWidget(browse_asm)
        asm_wrap = QWidget()
        asm_wrap.setLayout(asm_row)
        tpl_form.addRow("Assembly Template:", asm_wrap)

        self.sp_tpl = QLineEdit()
        sp_row = QHBoxLayout()
        sp_row.addWidget(self.sp_tpl, 1)
        browse_sp = QPushButton("Browse...")
        browse_sp.clicked.connect(lambda: self._browse_file(self.sp_tpl, "Tekla Templates (*.tpl)"))
        sp_row.addWidget(browse_sp)
        sp_wrap = QWidget()
        sp_wrap.setLayout(sp_row)
        tpl_form.addRow("Single Part Template:", sp_wrap)

        root.addWidget(tpl_group)

        # --- Drawing defaults ---
        draw_group = QGroupBox("Drawing Defaults")
        draw_form = QFormLayout(draw_group)
        draw_form.setSpacing(10)

        self.paper = QComboBox()
        self.paper.addItems(["A4", "A3", "A2", "A1"])
        draw_form.addRow("Default Paper:", self.paper)

        self.scale = QComboBox()
        self.scale.addItems(["1:5", "1:10", "1:15", "1:20", "1:25", "1:30", "1:40", "1:50", "1:75", "1:100"])
        draw_form.addRow("Default Scale:", self.scale)

        root.addWidget(draw_group)

        # --- Logging ---
        log_group = QGroupBox("Logging")
        log_form = QFormLayout(log_group)
        log_form.setSpacing(10)

        self.log_level = QComboBox()
        self.log_level.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
        log_form.addRow("Level:", self.log_level)

        root.addWidget(log_group)

        # --- Action buttons ---
        actions = QHBoxLayout()
        actions.addStretch()
        reset_btn = QPushButton("Reset to Defaults")
        reset_btn.setObjectName("GhostButton")
        reset_btn.clicked.connect(self._load_values)
        actions.addWidget(reset_btn)

        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self._save)
        actions.addWidget(save_btn)

        root.addLayout(actions)
        root.addStretch()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _load_values(self) -> None:
        self.dll_path.setText(self.cfg.get("tekla.dll_path", ""))
        self.use_mock.setCurrentText(str(self.cfg.get("tekla.use_mock_when_unavailable", True)).lower())
        self.timeout.setValue(int(self.cfg.get("tekla.connection_timeout_sec", 10)))
        self.asm_tpl.setText(self.cfg.get("templates.assembly_template", ""))
        self.sp_tpl.setText(self.cfg.get("templates.single_part_template", ""))
        self.paper.setCurrentText(self.cfg.get("drawing.default_paper", "A4"))
        self.scale.setCurrentText(self.cfg.get("drawing.default_scale", "1:20"))
        self.log_level.setCurrentText(self.cfg.get("logging.level", "INFO"))

    def _save(self) -> None:
        self.cfg.set("tekla.dll_path", self.dll_path.text().strip())
        self.cfg.set("tekla.use_mock_when_unavailable", self.use_mock.currentText() == "true")
        self.cfg.set("tekla.connection_timeout_sec", self.timeout.value())
        self.cfg.set("templates.assembly_template", self.asm_tpl.text().strip())
        self.cfg.set("templates.single_part_template", self.sp_tpl.text().strip())
        self.cfg.set("drawing.default_paper", self.paper.currentText())
        self.cfg.set("drawing.default_scale", self.scale.currentText())
        self.cfg.set("logging.level", self.log_level.currentText())
        log.success("Settings saved to config/app_config.json")

    def _browse_dir(self, target: QLineEdit) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select Directory")
        if path:
            target.setText(path)

    def _browse_file(self, target: QLineEdit, filter_str: str = "") -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select File", "", filter_str)
        if path:
            target.setText(path)
