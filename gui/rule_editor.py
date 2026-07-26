"""
Rule Editor.

Browse and edit JSON rule profiles. Provides:
    - Profile switcher (New / Duplicate / Delete)
    - Editable fields for paper / scale / views / dimension toggles /
      mark rules / section rules / detail rules / table columns /
      title block fields
    - Save back to disk
"""
from __future__ import annotations

import json
import copy
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.config import PROFILES_DIR, get_config_manager
from core.logger import get_logger
from core.rule_engine import get_rule_engine

log = get_logger("gui.rule_editor")


class RuleEditor(QWidget):
    """Browse and edit JSON rule profiles."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.cfg = get_config_manager()
        self.engine = get_rule_engine()
        self._current_profile: Optional[str] = None
        self._current_data: dict[str, Any] = {}
        self._build_ui()
        self._refresh_profiles()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        title = QLabel("Rules")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Edit JSON rule profiles that drive the smart drawing engine. "
            "Each profile defines paper size, scale, views, dimensions, marks, "
            "section/detail rules, table and title block."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        toolbar.addWidget(QLabel("Active Profile:"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(220)
        self.profile_combo.currentTextChanged.connect(self._on_profile_changed)
        toolbar.addWidget(self.profile_combo, 1)

        self.new_btn = QPushButton("New...")
        self.new_btn.clicked.connect(self._on_new_profile)
        toolbar.addWidget(self.new_btn)

        self.duplicate_btn = QPushButton("Duplicate...")
        self.duplicate_btn.clicked.connect(self._on_duplicate_profile)
        toolbar.addWidget(self.duplicate_btn)

        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(self._on_delete_profile)
        toolbar.addWidget(self.delete_btn)

        layout.addLayout(toolbar)

        # Splitter: left = form, right = raw JSON
        splitter = QSplitter(Qt.Horizontal)

        # Left: form editor
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 8, 0)

        scroll_form = self._build_form()
        left_layout.addWidget(scroll_form, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.save_btn = QPushButton("Save Profile")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.clicked.connect(self._save)
        btn_row.addWidget(self.save_btn)

        self.reset_btn = QPushButton("Reload")
        self.reset_btn.setObjectName("GhostButton")
        self.reset_btn.clicked.connect(self._reload_current)
        btn_row.addWidget(self.reset_btn)

        left_layout.addLayout(btn_row)

        splitter.addWidget(left)

        # Right: raw JSON preview
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.addWidget(QLabel("Raw JSON (read-only preview)"))
        self.json_view = QTextEdit()
        self.json_view.setReadOnly(True)
        right_layout.addWidget(self.json_view, 1)
        splitter.addWidget(right)

        splitter.setSizes([700, 400])
        layout.addWidget(splitter, 1)

    # ------------------------------------------------------------------
    # Form builder
    # ------------------------------------------------------------------
    def _build_form(self) -> QWidget:
        """Build the structured profile editor form."""
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        # --- Profile meta ---
        meta_group = QGroupBox("Profile Metadata")
        meta_form = QFormLayout(meta_group)
        self.f_name = QLineEdit()
        self.f_prefix = QLineEdit()
        self.f_type = QLineEdit()
        meta_form.addRow("Profile Name:", self.f_name)
        meta_form.addRow("Assembly Prefix:", self.f_prefix)
        meta_form.addRow("Assembly Type:", self.f_type)
        v.addWidget(meta_group)

        # --- Paper / Scale ---
        paper_group = QGroupBox("Paper & Scale")
        paper_form = QFormLayout(paper_group)
        self.f_paper = QComboBox()
        self.f_paper.addItems(["A4", "A3", "A2", "A1"])
        self.f_scale = QComboBox()
        self.f_scale.addItems(["1:5", "1:10", "1:15", "1:20", "1:25", "1:30", "1:40", "1:50", "1:75", "1:100"])
        paper_form.addRow("Default Paper:", self.f_paper)
        paper_form.addRow("Default Scale:", self.f_scale)
        v.addWidget(paper_group)

        # --- Views ---
        views_group = QGroupBox("Views")
        views_form = QFormLayout(views_group)
        self.f_views = QLineEdit()
        self.f_views.setPlaceholderText("FRONT, TOP, SIDE, SECTION_A (comma-separated)")
        views_form.addRow("Views:", self.f_views)

        # View rule checkboxes
        self.chk_front_hidden = QCheckBox("FRONT: hidden lines")
        self.chk_front_holes = QCheckBox("FRONT: show holes")
        self.chk_side_hidden = QCheckBox("SIDE: hidden lines")
        self.chk_side_holes = QCheckBox("SIDE: show holes")
        self.chk_top_hidden = QCheckBox("TOP: hidden lines")
        self.chk_top_holes = QCheckBox("TOP: show holes")
        for chk in [self.chk_front_hidden, self.chk_front_holes,
                    self.chk_side_hidden, self.chk_side_holes,
                    self.chk_top_hidden, self.chk_top_holes]:
            views_form.addRow(chk)
        v.addWidget(views_group)

        # --- Dimensions ---
        dim_group = QGroupBox("Dimensions")
        dim_form = QFormLayout(dim_group)
        self.dim_checks = {}
        for key, label in [
            ("overall_length", "Overall Length"),
            ("overall_depth", "Overall Depth"),
            ("flange_width", "Flange Width"),
            ("web_thickness", "Web Thickness"),
            ("stiffener_spacing", "Stiffener Spacing"),
            ("hole_grid", "Hole Grid"),
            ("edge_distances", "Edge Distances"),
        ]:
            chk = QCheckBox(label)
            self.dim_checks[key] = chk
            dim_form.addRow(chk)
        v.addWidget(dim_group)

        # --- Marks ---
        marks_group = QGroupBox("Marks")
        marks_form = QFormLayout(marks_group)
        self.chk_part_marks = QCheckBox("Part Marks")
        self.chk_bolt_marks = QCheckBox("Bolt Marks")
        self.chk_plate_side = QCheckBox("Plate Side Marks (FP, WB, BP, FG)")
        self.chk_group_stiffeners = QCheckBox("Group Similar Stiffeners")
        for chk in [self.chk_part_marks, self.chk_bolt_marks,
                    self.chk_plate_side, self.chk_group_stiffeners]:
            marks_form.addRow(chk)
        v.addWidget(marks_group)

        # --- Section / Detail ---
        sd_group = QGroupBox("Section & Detail Views")
        sd_form = QFormLayout(sd_group)
        self.chk_section_enabled = QCheckBox("Section Views Enabled")
        self.f_section_min_stiffeners = QSpinBox()
        self.f_section_min_stiffeners.setRange(0, 99)
        sd_form.addRow(self.chk_section_enabled)
        sd_form.addRow("Min Stiffeners for Section:", self.f_section_min_stiffeners)

        self.chk_detail_enabled = QCheckBox("Detail Views Enabled")
        self.f_detail_bolt_density = QSpinBox()
        self.f_detail_bolt_density.setRange(1, 50)
        sd_form.addRow(self.chk_detail_enabled)
        sd_form.addRow("Bolt Density Threshold:", self.f_detail_bolt_density)
        v.addWidget(sd_group)

        # --- Table ---
        table_group = QGroupBox("Parts Table")
        table_form = QFormLayout(table_group)
        self.chk_table_enabled = QCheckBox("Table Enabled")
        self.f_table_columns = QLineEdit()
        self.f_table_columns.setPlaceholderText("Mark, Profile, No., Length")
        table_form.addRow(self.chk_table_enabled)
        table_form.addRow("Columns:", self.f_table_columns)
        v.addWidget(table_group)

        v.addStretch()
        return container

    # ------------------------------------------------------------------
    # Profile management
    # ------------------------------------------------------------------
    def _refresh_profiles(self) -> None:
        current = self.profile_combo.currentText()
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(self.cfg.list_profiles())
        if current and current in self.cfg.list_profiles():
            self.profile_combo.setCurrentText(current)
        elif self.profile_combo.count() > 0:
            self.profile_combo.setCurrentIndex(0)
        self.profile_combo.blockSignals(False)
        self._on_profile_changed(self.profile_combo.currentText())

    def _on_profile_changed(self, name: str) -> None:
        if not name:
            return
        self._current_profile = name
        self._reload_current()

    def _reload_current(self) -> None:
        if not self._current_profile:
            return
        path = PROFILES_DIR / f"{self._current_profile}.json"
        if not path.exists():
            return
        try:
            with path.open("r", encoding="utf-8") as fh:
                self._current_data = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            log.error(f"Failed to load profile: {exc}")
            self._current_data = {}
        self._populate_form_from_data()
        self._update_json_preview()

    def _populate_form_from_data(self) -> None:
        d = self._current_data
        self.f_name.setText(str(d.get("profile_name", "")))
        self.f_prefix.setText(str(d.get("assembly_prefix", "")))
        self.f_type.setText(str(d.get("assembly_type", "")))
        self.f_paper.setCurrentText(str(d.get("paper_size", "A4")))
        self.f_scale.setCurrentText(str(d.get("scale", "1:20")))

        views = d.get("views") or []
        self.f_views.setText(", ".join(views))

        # view rules - default_rules.json may not be in profile, but profile might
        view_rules = d.get("view_rules") or {}
        front = view_rules.get("FRONT", {})
        side = view_rules.get("SIDE", {})
        top = view_rules.get("TOP", {})
        self.chk_front_hidden.setChecked(bool(front.get("hidden_lines", False)))
        self.chk_front_holes.setChecked(bool(front.get("show_holes", True)))
        self.chk_side_hidden.setChecked(bool(side.get("hidden_lines", False)))
        self.chk_side_holes.setChecked(bool(side.get("show_holes", False)))
        self.chk_top_hidden.setChecked(bool(top.get("hidden_lines", True)))
        self.chk_top_holes.setChecked(bool(top.get("show_holes", True)))

        # Dimensions
        dims = d.get("dimensions") or {}
        for key, chk in self.dim_checks.items():
            chk.setChecked(bool(dims.get(key, False)))

        # Marks
        marks = d.get("marks") or {}
        self.chk_part_marks.setChecked(bool(marks.get("part_marks", True)))
        self.chk_bolt_marks.setChecked(bool(marks.get("bolt_marks", True)))
        plate_side = marks.get("plate_side_marks", [])
        if isinstance(plate_side, list):
            self.chk_plate_side.setChecked(len(plate_side) > 0)
        else:
            self.chk_plate_side.setChecked(bool(plate_side))
        self.chk_group_stiffeners.setChecked(bool(marks.get("group_similar_stiffeners", False)))

        # Section / detail
        sec = d.get("section_view_rules") or {}
        self.chk_section_enabled.setChecked(bool(sec.get("enabled", False)))
        self.f_section_min_stiffeners.setValue(int(sec.get("min_stiffeners_for_section", 99)))
        det = d.get("detail_view_rules") or {}
        self.chk_detail_enabled.setChecked(bool(det.get("enabled", False)))
        self.f_detail_bolt_density.setValue(int(det.get("bolt_density_threshold", 6)))

        # Table
        table = d.get("table") or {}
        self.chk_table_enabled.setChecked(bool(table.get("enabled", True)))
        cols = table.get("columns") or []
        self.f_table_columns.setText(", ".join(cols))

    def _update_json_preview(self) -> None:
        try:
            text = json.dumps(self._current_data, indent=2, ensure_ascii=False)
        except (TypeError, ValueError):
            text = "(invalid JSON)"
        self.json_view.setPlainText(text)

    # ------------------------------------------------------------------
    # Save / New / Duplicate / Delete
    # ------------------------------------------------------------------
    def _save(self) -> None:
        if not self._current_profile:
            return
        # Update _current_data from form
        d = self._current_data
        d["profile_name"] = self.f_name.text().strip()
        d["assembly_prefix"] = self.f_prefix.text().strip()
        d["assembly_type"] = self.f_type.text().strip()
        d["paper_size"] = self.f_paper.currentText()
        d["scale"] = self.f_scale.currentText()
        d["views"] = [v.strip() for v in self.f_views.text().split(",") if v.strip()]

        d.setdefault("view_rules", {})
        d["view_rules"]["FRONT"] = {
            "hidden_lines": self.chk_front_hidden.isChecked(),
            "show_holes": self.chk_front_holes.isChecked(),
            "show_bolts": True,
            "show_welds": False,
            "view_direction": "FRONT",
        }
        d["view_rules"]["SIDE"] = {
            "hidden_lines": self.chk_side_hidden.isChecked(),
            "show_holes": self.chk_side_holes.isChecked(),
            "show_bolts": True,
            "show_welds": False,
            "view_direction": "SIDE",
        }
        d["view_rules"]["TOP"] = {
            "hidden_lines": self.chk_top_hidden.isChecked(),
            "show_holes": self.chk_top_holes.isChecked(),
            "show_bolts": True,
            "show_welds": False,
            "view_direction": "TOP",
        }

        d["dimensions"] = {k: chk.isChecked() for k, chk in self.dim_checks.items()}

        d["marks"] = {
            "part_marks": self.chk_part_marks.isChecked(),
            "bolt_marks": self.chk_bolt_marks.isChecked(),
            "plate_side_marks": ["FP", "WB", "BP", "FG"] if self.chk_plate_side.isChecked() else [],
            "group_similar_stiffeners": self.chk_group_stiffeners.isChecked(),
        }

        d["section_view_rules"] = {
            "enabled": self.chk_section_enabled.isChecked(),
            "min_stiffeners_for_section": self.f_section_min_stiffeners.value(),
            "preferred_position": (d.get("section_view_rules") or {}).get("preferred_position", "mid_span"),
        }
        d["detail_view_rules"] = {
            "enabled": self.chk_detail_enabled.isChecked(),
            "bolt_density_threshold": self.f_detail_bolt_density.value(),
            "preferred_regions": (d.get("detail_view_rules") or {}).get("preferred_regions", []),
        }

        d["table"] = {
            "enabled": self.chk_table_enabled.isChecked(),
            "columns": [c.strip() for c in self.f_table_columns.text().split(",") if c.strip()],
        }
        d.setdefault("title_block", {
            "enabled": True,
            "fields": ["drawing_title", "assembly_position", "project", "date", "scale", "drawn_by"],
        })

        path = PROFILES_DIR / f"{self._current_profile}.json"
        try:
            with path.open("w", encoding="utf-8") as fh:
                json.dump(d, fh, indent=2, ensure_ascii=False)
            self._current_data = d
            self._update_json_preview()
            log.success(f"Profile '{self._current_profile}' saved to {path}")
        except OSError as exc:
            log.error(f"Failed to save profile: {exc}")
            QMessageBox.critical(self, "Save Failed", str(exc))

    def _on_new_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "New Profile", "Profile name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        if (PROFILES_DIR / f"{name}.json").exists():
            QMessageBox.warning(self, "Exists", f"Profile '{name}' already exists.")
            return
        # Create blank
        blank = {
            "profile_name": name,
            "assembly_prefix": "",
            "assembly_type": "UNKNOWN",
            "paper_size": "A4",
            "scale": "1:20",
            "views": ["FRONT", "TOP"],
            "view_rules": {
                "FRONT": {"hidden_lines": False, "show_holes": True, "show_bolts": True, "show_welds": False, "view_direction": "FRONT"},
                "TOP": {"hidden_lines": True, "show_holes": True, "show_bolts": True, "show_welds": False, "view_direction": "TOP"},
            },
            "dimensions": {
                "overall_length": True, "overall_depth": False,
                "flange_width": False, "web_thickness": False,
                "stiffener_spacing": False, "hole_grid": True, "edge_distances": True,
            },
            "marks": {
                "part_marks": True, "bolt_marks": True,
                "plate_side_marks": [], "group_similar_stiffeners": False,
            },
            "section_view_rules": {"enabled": False, "min_stiffeners_for_section": 99, "preferred_position": "mid_span"},
            "detail_view_rules": {"enabled": True, "bolt_density_threshold": 6, "preferred_regions": []},
            "table": {"enabled": True, "columns": ["Mark", "Profile", "No.", "Length"]},
            "title_block": {"enabled": True, "fields": ["drawing_title", "assembly_position", "project", "date", "scale", "drawn_by"]},
        }
        path = PROFILES_DIR / f"{name}.json"
        try:
            with path.open("w", encoding="utf-8") as fh:
                json.dump(blank, fh, indent=2, ensure_ascii=False)
            log.success(f"Created new profile: {name}")
            self._refresh_profiles()
            self.profile_combo.setCurrentText(name)
        except OSError as exc:
            QMessageBox.critical(self, "Failed", str(exc))

    def _on_duplicate_profile(self) -> None:
        if not self._current_profile:
            return
        name, ok = QInputDialog.getText(
            self, "Duplicate Profile",
            f"Copy of '{self._current_profile}' as:",
            text=f"{self._current_profile}_copy",
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        if (PROFILES_DIR / f"{name}.json").exists():
            QMessageBox.warning(self, "Exists", f"Profile '{name}' already exists.")
            return
        src = PROFILES_DIR / f"{self._current_profile}.json"
        dst = PROFILES_DIR / f"{name}.json"
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
            data["profile_name"] = name
            dst.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            log.success(f"Duplicated profile: {self._current_profile} -> {name}")
            self._refresh_profiles()
            self.profile_combo.setCurrentText(name)
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.critical(self, "Failed", str(exc))

    def _on_delete_profile(self) -> None:
        if not self._current_profile:
            return
        # Don't allow deleting the 5 built-in profiles
        builtin = {"plate_girder", "column", "rafter", "wallpost", "joist"}
        if self._current_profile in builtin:
            QMessageBox.information(
                self, "Protected",
                "Built-in profiles cannot be deleted. Use Duplicate to experiment.",
            )
            return
        confirm = QMessageBox.question(
            self, "Delete Profile",
            f"Delete profile '{self._current_profile}'? This cannot be undone.",
        )
        if confirm != QMessageBox.Yes:
            return
        path = PROFILES_DIR / f"{self._current_profile}.json"
        try:
            path.unlink()
            log.warning(f"Deleted profile: {self._current_profile}")
            self._refresh_profiles()
        except OSError as exc:
            QMessageBox.critical(self, "Failed", str(exc))
