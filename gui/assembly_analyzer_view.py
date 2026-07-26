"""
Assembly Analyzer view.

Shows the structured analysis of the currently selected assembly:
    - Header card (position / type / overall dimensions)
    - Parts breakdown (WB=2, FP=4, FG=6, ST=8, NU=4)
    - Bolts grouped by diameter (7*D18, 9*D29, 3*D29)
    - Profiles + materials summary
    - Main part vs secondary parts count
    - Stiffener + plate counts (used by Section/Detail rules)
    - Unknown prefix warnings
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.assembly_analyzer import AssemblyAnalysis, AssemblyAnalyzer
from core.logger import get_logger
from gui.dashboard import _StatCard
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection

log = get_logger("gui.analyzer_view")


class AssemblyAnalyzerView(QWidget):
    """Right-pane view that shows the analysis of the selected assembly."""

    def __init__(
        self,
        connection: TeklaConnection,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.connection = connection
        self.adapter = TeklaAdapter(connection)
        self.analyzer = AssemblyAnalyzer()
        self._current_analysis: Optional[AssemblyAnalysis] = None
        self._build_ui()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        title = QLabel("Assembly Analyzer")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Structural breakdown of the selected assembly: parts, bolts, "
            "profiles, materials, overall dimensions and unknown-prefix warnings."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Top KPI row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.card_position = _StatCard("Assembly Position")
        self.card_type = _StatCard("Assembly Type")
        self.card_overall = _StatCard("Overall (L × W × H)")
        self.card_parts = _StatCard("Total Parts")
        self.card_bolts = _StatCard("Total Bolts")
        for c in [self.card_position, self.card_type, self.card_overall,
                  self.card_parts, self.card_bolts]:
            kpi_row.addWidget(c, 1)
        layout.addLayout(kpi_row)

        # Second KPI row
        kpi_row2 = QHBoxLayout()
        kpi_row2.setSpacing(10)
        self.card_stiffeners = _StatCard("Stiffeners")
        self.card_plates = _StatCard("Plates")
        self.card_main = _StatCard("Main Part")
        self.card_bolt_groups = _StatCard("Bolt Groups")
        self.card_unknown = _StatCard("Unknown Prefixes", accent="warning")
        for c in [self.card_stiffeners, self.card_plates, self.card_main,
                  self.card_bolt_groups, self.card_unknown]:
            kpi_row2.addWidget(c, 1)
        layout.addLayout(kpi_row2)

        # Body grid
        body_row = QHBoxLayout()
        body_row.setSpacing(14)

        # Left: parts summary + bolts
        left = QVBoxLayout()
        left.setSpacing(10)

        parts_group = QGroupBox("Parts Breakdown")
        parts_layout = QVBoxLayout(parts_group)
        self.parts_table = QTableWidget(0, 2)
        self.parts_table.setHorizontalHeaderLabels(["Prefix", "Count"])
        self.parts_table.verticalHeader().setVisible(False)
        self.parts_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.parts_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.parts_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        parts_layout.addWidget(self.parts_table)
        left.addWidget(parts_group)

        bolts_group = QGroupBox("Bolts Summary")
        bolts_layout = QVBoxLayout(bolts_group)
        self.bolts_table = QTableWidget(0, 4)
        self.bolts_table.setHorizontalHeaderLabels(["Mark", "Diameter (mm)", "Count", "Grade"])
        self.bolts_table.verticalHeader().setVisible(False)
        self.bolts_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.bolts_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        bolts_layout.addWidget(self.bolts_table)
        left.addWidget(bolts_group)

        body_row.addLayout(left, 1)

        # Right: profiles + materials + main part
        right = QVBoxLayout()
        right.setSpacing(10)

        main_group = QGroupBox("Main Part")
        main_layout = QVBoxLayout(main_group)
        self.main_label = QLabel("—")
        self.main_label.setStyleSheet("color:#e4e6eb; font-size:13px; padding:6px;")
        self.main_label.setWordWrap(True)
        main_layout.addWidget(self.main_label)
        right.addWidget(main_group)

        prof_group = QGroupBox("Profiles")
        prof_layout = QVBoxLayout(prof_group)
        self.prof_table = QTableWidget(0, 2)
        self.prof_table.setHorizontalHeaderLabels(["Profile", "Count"])
        self.prof_table.verticalHeader().setVisible(False)
        self.prof_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.prof_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.prof_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        prof_layout.addWidget(self.prof_table)
        right.addWidget(prof_group)

        mat_group = QGroupBox("Materials")
        mat_layout = QVBoxLayout(mat_group)
        self.mat_table = QTableWidget(0, 2)
        self.mat_table.setHorizontalHeaderLabels(["Material", "Count"])
        self.mat_table.verticalHeader().setVisible(False)
        self.mat_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.mat_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.mat_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        mat_layout.addWidget(self.mat_table)
        right.addWidget(mat_group)

        body_row.addLayout(right, 1)
        layout.addLayout(body_row, 1)

        # Footer
        footer_row = QHBoxLayout()
        footer_row.addStretch()

        self.refresh_btn = QPushButton("Re-analyze")
        self.refresh_btn.setObjectName("GhostButton")
        self.refresh_btn.clicked.connect(self._on_reanalyze)
        footer_row.addWidget(self.refresh_btn)

        layout.addLayout(footer_row)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_selected_position(self, position: str) -> None:
        log.info(f"Loading assembly for analysis: {position}")
        # Try the rich AssemblyInfo path first (preferred for real Tekla)
        info = self.adapter.get_assembly_info(position)
        if info is not None:
            log.info(f"Got AssemblyInfo for {position} (mock={info.is_mock})")
            self._current_analysis = self.analyzer.analyze_info(info)
            self._populate()
            return

        # Fallback: snapshot path
        log.info(f"AssemblyInfo unavailable, falling back to snapshot for {position}")
        snap = self.adapter.get_assembly_by_position(position)
        if snap is None:
            log.warning(f"Assembly not found: {position}")
            self._clear()
            return
        self._current_analysis = self.analyzer.analyze(snap)
        self._populate()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _populate(self) -> None:
        if self._current_analysis is None:
            self._clear()
            return

        a = self._current_analysis

        # KPI cards
        self.card_position.set_value(a.position)
        self.card_type.set_value(a.assembly_type)
        self.card_overall.set_value(
            f"{a.overall_length_mm:.0f} × {a.overall_width_mm:.0f} × {a.overall_height_mm:.0f}"
        )
        self.card_parts.set_value(str(a.part_count))
        self.card_bolts.set_value(str(a.bolt_count))
        self.card_stiffeners.set_value(str(a.stiffener_count))
        self.card_plates.set_value(str(a.plate_count))

        if a.main_part:
            main_text = (
                f"<b>{a.main_part['name']}</b><br>"
                f"Profile: {a.main_part['profile']}<br>"
                f"Material: {a.main_part['material']}<br>"
                f"Length: {a.main_part['length_mm']:.0f} mm"
            )
        else:
            main_text = "(none)"
        self.main_label.setText(main_text)
        self.card_main.set_value(a.main_part["name"] if a.main_part else "—")

        self.card_bolt_groups.set_value(str(len(a.bolt_groups)))

        if a.has_unknown_parts:
            self.card_unknown.set_value(
                f"{len(a.part_classification.unknown_parts) if a.part_classification else 0}"
            )
        else:
            self.card_unknown.set_value("0")

        # Parts breakdown table
        self.parts_table.setRowCount(0)
        if a.part_classification:
            cat_to_label = {
                "WEB_PLATE": "WB", "FP_PLATE": "FP", "BASE_PLATE": "BP",
                "FLANGE_PLATE": "FG", "STIFFENERS": "ST", "RIB": "RB",
                "GUSSET_PLATE": "GP", "COVER_PLATE": "CPL", "SPACER": "SPC",
                "OTHER": "NU", "UNKNOWN": "??",
            }
            for cat, count in sorted(
                a.part_classification.by_category.items(),
                key=lambda kv: (-kv[1], kv[0]),
            ):
                row = self.parts_table.rowCount()
                self.parts_table.insertRow(row)
                label = cat_to_label.get(cat, cat)
                self.parts_table.setItem(row, 0, QTableWidgetItem(label))
                count_item = QTableWidgetItem(str(count))
                count_item.setTextAlignment(Qt.AlignCenter)
                self.parts_table.setItem(row, 1, count_item)

        # Bolts table
        self.bolts_table.setRowCount(0)
        for bg in a.bolt_groups:
            row = self.bolts_table.rowCount()
            self.bolts_table.insertRow(row)
            self.bolts_table.setItem(row, 0, QTableWidgetItem(bg.mark))
            d_item = QTableWidgetItem(f"{bg.diameter_mm:g}")
            d_item.setTextAlignment(Qt.AlignCenter)
            self.bolts_table.setItem(row, 1, d_item)
            c_item = QTableWidgetItem(str(bg.count))
            c_item.setTextAlignment(Qt.AlignCenter)
            self.bolts_table.setItem(row, 2, c_item)
            self.bolts_table.setItem(row, 3, QTableWidgetItem(bg.grade))

        # Profiles table
        self.prof_table.setRowCount(0)
        for prof, count in sorted(a.profile_summary.items(), key=lambda kv: (-kv[1], kv[0])):
            row = self.prof_table.rowCount()
            self.prof_table.insertRow(row)
            self.prof_table.setItem(row, 0, QTableWidgetItem(prof))
            c_item = QTableWidgetItem(str(count))
            c_item.setTextAlignment(Qt.AlignCenter)
            self.prof_table.setItem(row, 1, c_item)

        # Materials table
        self.mat_table.setRowCount(0)
        for mat, count in sorted(a.material_summary.items(), key=lambda kv: (-kv[1], kv[0])):
            row = self.mat_table.rowCount()
            self.mat_table.insertRow(row)
            self.mat_table.setItem(row, 0, QTableWidgetItem(mat))
            c_item = QTableWidgetItem(str(count))
            c_item.setTextAlignment(Qt.AlignCenter)
            self.mat_table.setItem(row, 1, c_item)

    def _clear(self) -> None:
        self._current_analysis = None
        for card in [self.card_position, self.card_type, self.card_overall,
                     self.card_parts, self.card_bolts, self.card_stiffeners,
                     self.card_plates, self.card_main, self.card_bolt_groups,
                     self.card_unknown]:
            card.set_value("—")
        self.parts_table.setRowCount(0)
        self.bolts_table.setRowCount(0)
        self.prof_table.setRowCount(0)
        self.mat_table.setRowCount(0)
        self.main_label.setText("—")

    def _on_reanalyze(self) -> None:
        if self._current_analysis is None:
            return
        snap = self.adapter.get_assembly_by_position(self._current_analysis.position)
        if snap is None:
            return
        self._current_analysis = self.analyzer.analyze(snap)
        self._populate()
        log.success(f"Re-analyzed {self._current_analysis.position}")
