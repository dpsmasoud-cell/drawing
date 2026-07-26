"""
Main application window - hosts sidebar navigation + stacked content views
+ bottom log panel.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QDockWidget,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.assembly_analyzer import AssemblyAnalyzer
from core.config import get_config_manager
from core.logger import get_logger
from core.rule_engine import get_rule_engine
from gui.assembly_analyzer_view import AssemblyAnalyzerView
from gui.assembly_browser import AssemblyBrowser
from gui.dashboard import Dashboard
from gui.diagnostics_view import DiagnosticsView
from gui.drawing_generator import DrawingGenerator
from gui.drawing_preview import DrawingPreview
from gui.log_panel import LogPanel
from gui.rule_editor import RuleEditor
from gui.settings_window import SettingsWindow
from tekla.tekla_connection import TeklaConnection, get_connection

log = get_logger("gui.main_window")


THEME_PATH = Path(__file__).resolve().parent / "styles" / "proop_theme.qss"


# (icon, label) pairs for the sidebar
NAV_ITEMS = [
    ("◆", "Dashboard"),
    ("🔌", "Tekla Connection"),
    ("☷", "Assembly Browser"),
    ("◎", "Assembly Analyzer"),
    ("🔬", "Diagnostics"),
    ("✎", "Drawing Generator"),
    ("◰", "Drawing Preview"),
    ("≡", "Rules"),
    ("▢", "Templates"),
    ("⚙", "Settings"),
    ("☰", "Logs"),
]


class _NavButton(QFrame):
    """Custom sidebar nav button (clickable + checkable)."""

    def __init__(self, icon: str, label: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("NavButtonWrap")
        self.setFixedHeight(44)
        self._checked = False
        self._label_text = label

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(10)

        self.icon_label = QLabel(icon)
        self.icon_label.setObjectName("NavButtonIcon")
        self.icon_label.setStyleSheet("font-size:15px;")
        self.icon_label.setFixedWidth(22)
        layout.addWidget(self.icon_label)

        self.text_label = QLabel(label)
        self.text_label.setObjectName("NavButton")
        layout.addWidget(self.text_label, 1)
        self._apply_style()

    @property
    def label(self) -> str:
        return self._label_text

    def mousePressEvent(self, event) -> None:  # noqa: D401
        if event.button() == Qt.LeftButton:
            self.window().select_nav(self._label_text)
        super().mousePressEvent(event)

    def set_checked(self, checked: bool) -> None:
        self._checked = checked
        self._apply_style()

    def _apply_style(self) -> None:
        if self._checked:
            self.setStyleSheet(
                "QFrame#NavButtonWrap { background-color:#1f232b; "
                "border-left:3px solid #00d4aa; }"
                "QLabel#NavButton { color:#00d4aa; font-weight:600; }"
            )
        else:
            self.setStyleSheet(
                "QFrame#NavButtonWrap { background:transparent; border:none; }"
                "QFrame#NavButtonWrap:hover { background-color:#1f232b; }"
                "QLabel#NavButton { color:#9ca3af; }"
            )


class Sidebar(QFrame):
    """Left navigation sidebar with logo + nav buttons + footer."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(240)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Logo
        logo = QLabel("◆  TSDAE")
        logo.setObjectName("SidebarLogo")
        layout.addWidget(logo)

        sub = QLabel("Tekla Smart Drawing Automation")
        sub.setObjectName("SidebarSubtitle")
        layout.addWidget(sub)

        # Nav buttons
        self.buttons: list[_NavButton] = []
        for icon, label in NAV_ITEMS:
            btn = _NavButton(icon, label)
            self.buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch()

        # Footer
        footer = QLabel("v1.0.0  •  Tekla 2024")
        footer.setObjectName("SidebarFooter")
        layout.addWidget(footer)

        # Default selection
        if self.buttons:
            self.buttons[0].set_checked(True)


class MainWindow(QMainWindow):
    """Top-level application window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Tekla Smart Drawing Automation Engine")
        self.resize(1440, 900)
        self.setMinimumSize(1200, 760)

        self.connection: TeklaConnection = get_connection()
        self._build_central()
        self._build_log_dock()
        self._build_toolbar()
        self._apply_theme()
        self._connect_signals()

        # Initial connection attempt (will fall back to Mock if Tekla missing)
        log.info("Application starting - connecting to Tekla...")
        self.connection.connect()
        self._refresh_views()

    # ------------------------------------------------------------------
    # UI scaffolding
    # ------------------------------------------------------------------
    def _build_central(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = Sidebar()
        root.addWidget(self.sidebar)

        # Right-side: top bar + stacked content
        right = QFrame()
        right.setObjectName("ContentStack")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Top bar
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(64)
        topbar_layout = QHBoxLayout(topbar)
        topbar_layout.setContentsMargins(24, 0, 24, 0)

        self.topbar_title = QLabel("Dashboard")
        self.topbar_title.setObjectName("TopBarTitle")
        topbar_layout.addWidget(self.topbar_title)
        topbar_layout.addStretch()

        self.topbar_status = QLabel("⚪ Unknown")
        self.topbar_status.setStyleSheet("color:#9ca3af; font-weight:600;")
        topbar_layout.addWidget(self.topbar_status)

        right_layout.addWidget(topbar)

        # Stacked content
        self.stack = QStackedWidget()
        self.stack.setObjectName("ContentStack")

        self.page_dashboard = Dashboard(self.connection)
        self.page_connection = self._build_connection_page()
        self.page_assembly = AssemblyBrowser(self.connection)
        self.page_analyzer = AssemblyAnalyzerView(self.connection)
        self.page_diagnostics = DiagnosticsView(self.connection)
        self.page_generator = DrawingGenerator(self.connection)
        self.page_preview = DrawingPreview()
        self.page_rules = RuleEditor()
        self.page_templates = self._build_templates_page()
        self.page_settings = SettingsWindow()
        self.page_logs = self._build_logs_page()

        for page in [
            self.page_dashboard,
            self.page_connection,
            self.page_assembly,
            self.page_analyzer,
            self.page_diagnostics,
            self.page_generator,
            self.page_preview,
            self.page_rules,
            self.page_templates,
            self.page_settings,
            self.page_logs,
        ]:
            self.stack.addWidget(page)

        # Wire cross-page signals
        self.page_assembly.assembly_selected.connect(self._on_assembly_selected)
        self.page_assembly.status_message.connect(self._on_status_message)
        self.page_diagnostics.status_message.connect(self._on_status_message)

        right_layout.addWidget(self.stack, 1)
        root.addWidget(right, 1)

        self.setCentralWidget(central)

    def _build_log_dock(self) -> None:
        self.log_panel = LogPanel()
        dock = QDockWidget("Log", self)
        dock.setObjectName("LogDock")
        dock.setWidget(self.log_panel)
        dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetClosable)
        dock.setAllowedAreas(Qt.BottomDockWidgetArea | Qt.TopDockWidgetArea)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        dock.setMinimumHeight(180)
        dock.setMaximumHeight(360)

    def _build_toolbar(self) -> None:
        toolbar = QToolBar("Main")
        toolbar.setIconSize(QSize(16, 16))
        toolbar.setMovable(False)
        toolbar.setFloatable(False)

        refresh = QAction("Refresh", self)
        refresh.setShortcut("F5")
        refresh.triggered.connect(self._refresh_views)
        toolbar.addAction(refresh)

        toolbar.addSeparator()

        check = QAction("Check Tekla", self)
        check.triggered.connect(self._on_check_connection)
        toolbar.addAction(check)

        about = QAction("About", self)
        about.triggered.connect(self._on_about)
        toolbar.addAction(about)

        self.addToolBar(toolbar)

    # ------------------------------------------------------------------
    # Stub pages (replaced in later phases)
    # ------------------------------------------------------------------
    def _build_connection_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        title = QLabel("Tekla Connection")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Inspect the live Tekla Structures 2024 connection status. "
            "If Tekla is unavailable, the app falls back to Mock mode so you "
            "can still exercise the GUI, rule engine and tests."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        info_group = QGroupBox("Connection Info")
        form = QFormLayout(info_group)
        form.setSpacing(10)

        self.lbl_status = QLabel("⚪ Unknown")
        self.lbl_version = QLabel("—")
        self.lbl_model = QLabel("—")
        self.lbl_dll = QLabel("—")
        self.lbl_mode = QLabel("—")

        for label_text, widget in [
            ("Status:", self.lbl_status),
            ("Tekla Version:", self.lbl_version),
            ("Model Path:", self.lbl_model),
            ("DLL Path:", self.lbl_dll),
            ("Mode:", self.lbl_mode),
        ]:
            form.addRow(label_text, widget)

        layout.addWidget(info_group)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        reconnect_btn = QPushButton("Reconnect")
        reconnect_btn.setObjectName("PrimaryButton")
        reconnect_btn.clicked.connect(self._on_reconnect)
        btn_row.addWidget(reconnect_btn)

        check_btn = QPushButton("Check Connection")
        check_btn.clicked.connect(self._on_check_connection)
        btn_row.addWidget(check_btn)
        layout.addLayout(btn_row)
        layout.addStretch()
        return page

    def _build_generator_page(self) -> QWidget:
        """Legacy stub kept for compatibility - replaced by DrawingGenerator widget."""
        # The real generator is gui/drawing_generator.DrawingGenerator.
        # This stub is no longer used but kept to avoid breaking any external
        # references during the Phase 3 transition.
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.addWidget(QLabel("Generator stub - replaced by DrawingGenerator."))
        return page

    def _build_templates_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        title = QLabel("Templates")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Configure Assembly Drawing and Single Part templates (.tpl). "
            "Path values are stored in config/app_config.json."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        cfg = get_config_manager()
        asm_path = cfg.get("templates.assembly_template", "")
        sp_path = cfg.get("templates.single_part_template", "")

        group = QGroupBox("Template Paths")
        form = QFormLayout(group)
        form.addRow("Assembly Drawing:", QLabel(asm_path or "(not configured)"))
        form.addRow("Single Part:", QLabel(sp_path or "(not configured)"))
        layout.addWidget(group)
        layout.addStretch()
        return page

    def _build_logs_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        title = QLabel("Logs")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Full application log. Same content as the bottom dock, with more room."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Reuse a second LogPanel-like view backed by the same buffer
        from gui.log_panel import LogPanel
        self.full_log_panel = LogPanel()
        layout.addWidget(self.full_log_panel, 1)
        return page

    # ------------------------------------------------------------------
    # Styling
    # ------------------------------------------------------------------
    def _apply_theme(self) -> None:
        try:
            qss = THEME_PATH.read_text(encoding="utf-8")
            self.setStyleSheet(qss)
            log.info(f"Loaded theme: {THEME_PATH.name}")
        except OSError as exc:
            log.error(f"Failed to load theme: {exc}")

    # ------------------------------------------------------------------
    # Signals
    # ------------------------------------------------------------------
    def _connect_signals(self) -> None:
        self.page_dashboard.request_refresh.connect(self._refresh_views)

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def select_nav(self, label: str) -> None:
        # Map nav label -> stacked page index
        mapping = {
            "Dashboard": 0,
            "Tekla Connection": 1,
            "Assembly Browser": 2,
            "Assembly Analyzer": 3,
            "Diagnostics": 4,
            "Drawing Generator": 5,
            "Drawing Preview": 6,
            "Rules": 7,
            "Templates": 8,
            "Settings": 9,
            "Logs": 10,
        }
        idx = mapping.get(label, 0)
        self.stack.setCurrentIndex(idx)
        self.topbar_title.setText(label)
        for btn in self.sidebar.buttons:
            btn.set_checked(btn.label == label)

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------
    def _refresh_views(self) -> None:
        info = self.connection.info
        # Sidebar status text
        icons = {
            "connected": "🟢 Connected",
            "disconnected": "🔴 Disconnected",
            "unknown": "⚪ Unknown",
        }
        status_text = icons.get(info.status.value, "⚪ Unknown")
        if info.is_mock:
            status_text += " (Mock)"
        self.topbar_status.setText(status_text)

        # Dashboard refresh
        self.page_dashboard.refresh()

        # Connection page refresh
        self.lbl_status.setText(status_text)
        self.lbl_status.setStyleSheet(
            "color:#00d4aa; font-weight:600;" if info.status.value == "connected"
            else "color:#ef4444; font-weight:600;" if info.status.value == "disconnected"
            else "color:#9ca3af; font-weight:600;"
        )
        self.lbl_version.setText(info.version or "—")
        self.lbl_model.setText(info.model_path or "—")
        self.lbl_dll.setText(info.dll_path or "—")
        self.lbl_mode.setText("Mock" if info.is_mock else ("Live" if info.status.value == "connected" else "—"))

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _on_check_connection(self) -> None:
        log.info("Check connection clicked")
        self.connection.check_connection()
        self._refresh_views()

    def _on_reconnect(self) -> None:
        log.info("Reconnect clicked")
        self.connection.connect()
        self._refresh_views()

    def _on_about(self) -> None:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.about(
            self,
            "About TSDAE",
            "<h3>Tekla Smart Drawing Automation Engine</h3>"
            "<p>Version 1.0.0</p>"
            "<p>Rule-based smart drawing automation for Tekla Structures 2024.</p>"
            "<p>Built with PySide6 + pythonnet.</p>",
        )

    # ------------------------------------------------------------------
    # Cross-page wiring
    # ------------------------------------------------------------------
    def _on_status_message(self, msg: str) -> None:
        """Update the top-bar status text from child pages."""
        self.topbar_status.setToolTip(msg)

    def _on_assembly_selected(self, position: str) -> None:
        """Called when Assembly Browser emits assembly_selected."""
        self.page_analyzer.set_selected_position(position)
        self.page_generator.set_selected_position(position)
        # Update dashboard KPI cards
        snap = self.page_assembly.adapter.get_assembly_by_position(position)
        if snap:
            self.page_dashboard.update_selected_assembly(
                snap.position, snap.assembly_type, snap.part_count, snap.bolt_count,
            )
        # Jump to the Analyzer page
        self.select_nav("Assembly Analyzer")
        log.success(f"Assembly loaded into Analyzer + Generator: {position}")
