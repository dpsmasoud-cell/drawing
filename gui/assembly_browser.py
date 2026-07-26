"""
Assembly Browser.

Lists assemblies from the connected Tekla model (or mock) in a searchable,
filterable table. Supports:
    - Search by position / name / profile / material
    - Type filter
    - Multi-select
    - "Use Tekla Selection" — read current Tekla model selection
    - Background loading (no GUI freeze)
    - Diagnostics panel access

Emits `assembly_selected(position)` when the user picks an assembly.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.logger import get_logger
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter
from tekla.tekla_connection import TeklaConnection
from tekla.workers import AssemblyLoadWorker, SelectionReadWorker

log = get_logger("gui.assembly_browser")


# Columns of the assembly table
COL_POSITION = 0
COL_NAME = 1
COL_TYPE = 2
COL_PROFILE = 3
COL_MATERIAL = 4
COL_LENGTH = 5
COL_PARTS = 6
COL_BOLTS = 7
COL_BBOX = 8
COL_WEIGHT = 9
COL_IDENT = 10  # hidden internal id


class AssemblyBrowser(QWidget):
    """Lists assemblies and lets the user select one for drawing."""

    assembly_selected = Signal(str)  # emits position like "PG5/1"
    status_message = Signal(str)     # emits status text for status bar

    def __init__(
        self,
        connection: TeklaConnection,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.connection = connection
        self.adapter = TeklaAdapter(connection)
        self._snapshots: List[AssemblySnapshot] = []
        self._load_worker: Optional[AssemblyLoadWorker] = None
        self._selection_worker: Optional[SelectionReadWorker] = None
        self._build_ui()
        # Don't auto-refresh here; the main window triggers it after connect.

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        # Title
        title = QLabel("Assembly Browser")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Browse assemblies in the connected Tekla model. "
            "Double-click (or click + press Select) to send an assembly to the analyzer."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by position / name / profile / material...")
        self.search.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.search, 2)

        toolbar.addWidget(QLabel("Type:"))
        self.type_filter = QComboBox()
        self.type_filter.addItem("All")
        self.type_filter.currentTextChanged.connect(self._apply_filter)
        toolbar.addWidget(self.type_filter)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setObjectName("PrimaryButton")
        self.refresh_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh)
        toolbar.addWidget(self.refresh_btn)

        self.use_selection_btn = QPushButton("Use Tekla Selection")
        self.use_selection_btn.setCursor(Qt.PointingHandCursor)
        self.use_selection_btn.clicked.connect(self._use_tekla_selection)
        toolbar.addWidget(self.use_selection_btn)

        layout.addLayout(toolbar)

        # Status row (shown during background loading)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color:#00d4aa; font-size:12px;")
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        # Table
        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels([
            "Position", "Name", "Type", "Profile", "Material",
            "Length (mm)", "Parts", "Bolts", "BBox (mm)", "Weight (kg)", "#"
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setColumnHidden(COL_IDENT, True)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for col in (COL_PARTS, COL_BOLTS, COL_LENGTH, COL_WEIGHT, COL_IDENT):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.table.doubleClicked.connect(self._on_row_double_clicked)
        layout.addWidget(self.table, 1)

        # Footer
        footer_row = QHBoxLayout()
        self.count_label = QLabel("0 assemblies")
        self.count_label.setStyleSheet("color:#6b7280; font-size:12px;")
        footer_row.addWidget(self.count_label)
        footer_row.addStretch()

        select_btn = QPushButton("Select for Drawing →")
        select_btn.setObjectName("PrimaryButton")
        select_btn.setCursor(Qt.PointingHandCursor)
        select_btn.clicked.connect(self._on_select_clicked)
        footer_row.addWidget(select_btn)

        layout.addLayout(footer_row)

    # ------------------------------------------------------------------
    # Refresh (background)
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Trigger a background refresh of the assembly list."""
        if self._load_worker is not None and self._load_worker.isRunning():
            log.info("Refresh already in progress - skipping")
            return

        log.info("Refresh requested")
        self.refresh_btn.setEnabled(False)
        self.use_selection_btn.setEnabled(False)
        self.status_label.setText("Querying Tekla model...")
        self.status_label.setVisible(True)
        self.status_message.emit("Refreshing assembly list...")

        self._load_worker = AssemblyLoadWorker(self.adapter, self)
        self._load_worker.progress.connect(self._on_load_progress)
        self._load_worker.finished_assemblies.connect(self._on_load_finished)
        self._load_worker.failed.connect(self._on_load_failed)
        self._load_worker.start()

    def _on_load_progress(self, msg: str) -> None:
        self.status_label.setText(msg)
        self.status_message.emit(msg)

    def _on_load_finished(self, snapshots: List[AssemblySnapshot]) -> None:
        self._snapshots = snapshots
        self._populate_type_filter()
        self._apply_filter()
        self.count_label.setText(f"{len(self._snapshots)} assemblies")
        self.status_label.setVisible(False)
        self.refresh_btn.setEnabled(True)
        self.use_selection_btn.setEnabled(True)
        self.status_message.emit(f"Loaded {len(self._snapshots)} assemblies")
        log.info(f"Assembly browser updated: {len(self._snapshots)} assemblies")

    def _on_load_failed(self, error: str) -> None:
        self.status_label.setText(f"Load failed: {error}")
        self.status_label.setStyleSheet("color:#ef4444; font-size:12px;")
        self.refresh_btn.setEnabled(True)
        self.use_selection_btn.setEnabled(True)
        self.status_message.emit(f"Load failed: {error}")
        log.error(f"Assembly load failed: {error}")

    def _populate_type_filter(self) -> None:
        types = sorted({s.assembly_type for s in self._snapshots})
        current = self.type_filter.currentText()
        self.type_filter.blockSignals(True)
        self.type_filter.clear()
        self.type_filter.addItem("All")
        self.type_filter.addItems(types)
        if current in types or current == "All":
            self.type_filter.setCurrentText(current)
        self.type_filter.blockSignals(False)

    # ------------------------------------------------------------------
    # Filtering
    # ------------------------------------------------------------------
    def _apply_filter(self) -> None:
        search = self.search.text().strip().lower()
        type_filter = self.type_filter.currentText()

        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)

        for snap in self._snapshots:
            if type_filter != "All" and snap.assembly_type != type_filter:
                continue
            if search:
                haystack = " ".join([
                    snap.position.lower(),
                    snap.name.lower(),
                    snap.main_part_profile.lower(),
                    snap.main_part_material.lower(),
                ])
                if search not in haystack:
                    continue

            row = self.table.rowCount()
            self.table.insertRow(row)

            items = [
                (COL_POSITION, snap.position),
                (COL_NAME, snap.name),
                (COL_TYPE, snap.assembly_type),
                (COL_PROFILE, snap.main_part_profile or "—"),
                (COL_MATERIAL, snap.main_part_material or "—"),
                (COL_LENGTH, f"{snap.main_part_length_mm:.0f}" if snap.main_part_length_mm else "—"),
                (COL_PARTS, str(snap.part_count)),
                (COL_BOLTS, str(snap.bolt_count)),
                (COL_BBOX, f"{snap.bounding_box_mm[0]:.0f} × {snap.bounding_box_mm[1]:.0f} × {snap.bounding_box_mm[2]:.0f}"),
                (COL_WEIGHT, f"{snap.assembly_weight_kg:.1f}" if snap.assembly_weight_kg else "—"),
                (COL_IDENT, snap.identifier),
            ]
            for col, val in items:
                item = QTableWidgetItem(val)
                item.setData(Qt.UserRole, snap.position)
                if col in (COL_PARTS, COL_BOLTS, COL_LENGTH, COL_WEIGHT):
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)

        self.table.setSortingEnabled(True)

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------
    def _on_row_double_clicked(self, index) -> None:
        position = self._position_at_index(index)
        if position:
            self._emit_selection(position)

    def _on_select_clicked(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            log.warning("No assembly selected")
            self.status_message.emit("No assembly selected — pick a row first")
            return
        position = self._position_at_index(rows[0])
        if position:
            self._emit_selection(position)

    def _emit_selection(self, position: str) -> None:
        log.info(f"Assembly selected: {position}")
        self.status_message.emit(f"Selected: {position}")
        self.assembly_selected.emit(position)

    def _position_at_index(self, index) -> Optional[str]:
        item = self.table.item(index.row(), COL_POSITION)
        if item is None:
            return None
        return item.data(Qt.UserRole) or item.text()

    def _use_tekla_selection(self) -> None:
        """Read the current Tekla selection in a background thread."""
        if self._selection_worker is not None and self._selection_worker.isRunning():
            log.info("Selection read already in progress")
            return

        log.info("Reading Tekla current selection (background)")
        self.use_selection_btn.setEnabled(False)
        self.refresh_btn.setEnabled(False)
        self.status_label.setText("Reading Tekla selection...")
        self.status_label.setVisible(True)
        self.status_message.emit("Reading Tekla selection...")

        self._selection_worker = SelectionReadWorker(self.adapter, self)
        self._selection_worker.progress.connect(self._on_selection_progress)
        self._selection_worker.finished_selection.connect(self._on_selection_finished)
        self._selection_worker.failed.connect(self._on_selection_failed)
        self._selection_worker.start()

    def _on_selection_progress(self, msg: str) -> None:
        self.status_label.setText(msg)
        self.status_message.emit(msg)

    def _on_selection_finished(self, snaps: List[AssemblySnapshot]) -> None:
        self.refresh_btn.setEnabled(True)
        self.use_selection_btn.setEnabled(True)

        if not snaps:
            self.status_label.setText("No assemblies in Tekla selection")
            self.status_label.setStyleSheet("color:#f59e0b; font-size:12px;")
            self.status_message.emit("No assemblies in Tekla selection")
            log.warning("No assemblies in Tekla selection")
            return

        # If multiple assemblies were selected, take the first one
        # (or could show a chooser — for now we take the first)
        if len(snaps) == 1:
            snap = snaps[0]
            self.status_label.setText(f"Selected: {snap.position}")
            self.status_label.setStyleSheet("color:#00d4aa; font-size:12px;")
            self.status_message.emit(f"Selected from Tekla: {snap.position}")
            self._emit_selection(snap.position)
        else:
            # Multiple — pick the first and inform the user
            snap = snaps[0]
            self.status_label.setText(
                f"Selected {len(snaps)} assemblies — using first: {snap.position}"
            )
            self.status_label.setStyleSheet("color:#00d4aa; font-size:12px;")
            self.status_message.emit(
                f"Selected {len(snaps)} assemblies — using first: {snap.position}"
            )
            log.info(
                f"Multiple assemblies selected ({len(snaps)}). "
                f"Using first: {snap.position}. Others: "
                f"{[s.position for s in snaps[1:]]}"
            )
            self._emit_selection(snap.position)

    def _on_selection_failed(self, error: str) -> None:
        self.refresh_btn.setEnabled(True)
        self.use_selection_btn.setEnabled(True)
        self.status_label.setText(f"Selection read failed: {error}")
        self.status_label.setStyleSheet("color:#ef4444; font-size:12px;")
        self.status_message.emit(f"Selection read failed: {error}")
        log.error(f"Selection read failed: {error}")

    # ------------------------------------------------------------------
    # Public accessors
    # ------------------------------------------------------------------
    def current_selection(self) -> Optional[AssemblySnapshot]:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        position = self._position_at_index(rows[0])
        if not position:
            return None
        return next((s for s in self._snapshots if s.position == position), None)
