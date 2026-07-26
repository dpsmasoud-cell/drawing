"""
Drawing Generator view.

End-to-end pipeline UI:
    - Pick assembly from the current selection (or auto-pick from analyzer)
    - Pick profile + paper + scale overrides
    - Run DrawingBuilder.run(...)
    - Show plan summary (paper / scale / views / dimensions / marks / table / title)
    - Send result to the Drawing Preview page
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.assembly_analyzer import AssemblyAnalyzer
from core.drawing_builder import DrawingBuildResult, DrawingBuilder
from core.logger import get_logger
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection

log = get_logger("gui.generator")


class DrawingGenerator(QWidget):
    """Pipeline UI that runs the DrawingBuilder."""

    build_completed = Signal(object)  # emits DrawingBuildResult

    def __init__(
        self,
        connection: TeklaConnection,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.connection = connection
        self.adapter = TeklaAdapter(connection)
        self.builder = DrawingBuilder(connection=connection)
        self._selected_position: Optional[str] = None
        self._last_result: Optional[DrawingBuildResult] = None
        self._build_ui()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        title = QLabel("Drawing Generator")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Run the full smart drawing pipeline: analyze → plan → build views "
            "→ build table → build title block → (apply to Tekla when live)."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Target assembly
        target_group = QGroupBox("Target Assembly")
        target_form = QFormLayout(target_group)
        self.target_label = QLabel("(no assembly selected)")
        self.target_label.setStyleSheet("color:#e4e6eb; font-weight:600;")
        target_form.addRow("Selected:", self.target_label)

        pick_row = QHBoxLayout()
        self.pick_btn = QPushButton("Pick from Browser")
        self.pick_btn.clicked.connect(self._on_pick_from_browser)
        pick_row.addWidget(self.pick_btn)

        self.use_selection_btn = QPushButton("Use Tekla Selection")
        self.use_selection_btn.clicked.connect(self._on_use_tekla_selection)
        pick_row.addWidget(self.use_selection_btn)

        pick_row.addStretch()
        target_form.addRow(pick_row)
        layout.addWidget(target_group)

        # Build options
        opt_group = QGroupBox("Build Options")
        opt_form = QFormLayout(opt_group)

        self.profile_combo = QComboBox()
        from core.rule_engine import get_rule_engine
        self.profile_combo.addItems(get_rule_engine().list_profiles())
        opt_form.addRow("Profile:", self.profile_combo)

        self.paper_combo = QComboBox()
        self.paper_combo.addItems(["(auto)", "A4", "A3", "A2", "A1"])
        opt_form.addRow("Paper Override:", self.paper_combo)

        self.scale_combo = QComboBox()
        self.scale_combo.addItems(
            ["(auto)", "1:5", "1:10", "1:15", "1:20", "1:25", "1:30",
             "1:40", "1:50", "1:75", "1:100"]
        )
        opt_form.addRow("Scale Override:", self.scale_combo)

        self.apply_tekla_chk = QCheckBox("Apply to Tekla (when live)")
        self.apply_tekla_chk.setChecked(True)
        opt_form.addRow(self.apply_tekla_chk)

        layout.addWidget(opt_group)

        # Action row
        action_row = QHBoxLayout()
        action_row.addStretch()
        self.run_btn = QPushButton("▶  Build Drawing")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.setMinimumWidth(180)
        self.run_btn.setMinimumHeight(38)
        self.run_btn.clicked.connect(self._on_build)
        action_row.addWidget(self.run_btn)
        layout.addLayout(action_row)

        # Result summary
        result_group = QGroupBox("Build Result")
        result_layout = QVBoxLayout(result_group)
        self.result_view = QTextEdit()
        self.result_view.setReadOnly(True)
        self.result_view.setMinimumHeight(220)
        result_layout.addWidget(self.result_view)

        send_row = QHBoxLayout()
        send_row.addStretch()
        self.send_preview_btn = QPushButton("Send to Preview →")
        self.send_preview_btn.setObjectName("PrimaryButton")
        self.send_preview_btn.setEnabled(False)
        self.send_preview_btn.clicked.connect(self._on_send_to_preview)
        send_row.addWidget(self.send_preview_btn)
        result_layout.addLayout(send_row)

        layout.addWidget(result_group, 1)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_selected_position(self, position: Optional[str]) -> None:
        self._selected_position = position
        self.target_label.setText(position or "(no assembly selected)")
        if position:
            # Auto-pick matching profile if possible
            snap = self.adapter.get_assembly_by_position(position)
            if snap:
                type_to_profile = {
                    "PLATE_GIRDER": "plate_girder",
                    "COLUMN": "column",
                    "RAFTER": "rafter",
                    "WALLPOST": "wallpost",
                    "JOIST": "joist",
                }
                p = type_to_profile.get(snap.assembly_type)
                if p:
                    idx = self.profile_combo.findText(p)
                    if idx >= 0:
                        self.profile_combo.setCurrentIndex(idx)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _on_pick_from_browser(self) -> None:
        # Switch to the Assembly Browser page so user can pick
        if self.window() is not None and hasattr(self.window(), "select_nav"):
            self.window().select_nav("Assembly Browser")
        log.info("Switch to Assembly Browser to pick an assembly")

    def _on_use_tekla_selection(self) -> None:
        snaps = self.adapter.get_current_selection()
        if not snaps:
            log.warning("No assembly selected in Tekla")
            return
        self.set_selected_position(snaps[0].position)

    def _on_build(self) -> None:
        if not self._selected_position:
            log.warning("Cannot build - no assembly selected")
            return

        snap = self.adapter.get_assembly_by_position(self._selected_position)
        if snap is None:
            log.error(f"Assembly not found: {self._selected_position}")
            return

        profile = self.profile_combo.currentText()
        paper = self.paper_combo.currentText()
        paper_override = None if paper == "(auto)" else paper
        scale = self.scale_combo.currentText()
        scale_override = None if scale == "(auto)" else scale
        apply_tekla = self.apply_tekla_chk.isChecked()

        log.info(f"Building drawing for {snap.position} (profile={profile}, paper={paper}, scale={scale})")
        try:
            result = self.builder.run(
                snapshot=snap,
                profile_name=profile,
                paper_override=paper_override,
                scale_override=scale_override,
                apply_to_tekla=apply_tekla,
            )
        except Exception as exc:  # noqa: BLE001
            log.error(f"Drawing build failed: {exc}")
            self.result_view.setPlainText(f"BUILD FAILED:\n{exc}")
            return

        self._last_result = result
        self._render_result(result)
        self.send_preview_btn.setEnabled(True)
        self.build_completed.emit(result)

    def _on_send_to_preview(self) -> None:
        if self._last_result is None:
            return
        if self.window() and hasattr(self.window(), "page_preview"):
            self.window().page_preview.set_build_result(self._last_result)
            self.window().select_nav("Drawing Preview")
            log.success(f"Sent build result to Preview: {self._last_result.plan.assembly_position}")

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------
    def _render_result(self, r: DrawingBuildResult) -> None:
        p = r.plan
        lines = []
        lines.append("=" * 60)
        lines.append(f" DRAWING BUILD RESULT — {p.assembly_position}")
        lines.append("=" * 60)
        lines.append("")
        lines.append(f"Assembly Type:      {p.assembly_type}")
        lines.append(f"Overall (mm):       {p.overall_length_mm:.0f} × {p.overall_width_mm:.0f} × {p.overall_height_mm:.0f}")
        lines.append(f"Parts / Bolts:      {p.part_count} / {p.bolt_count}")
        lines.append(f"Stiffeners:         {p.stiffener_count}")
        lines.append(f"Plates:             {p.plate_count}")
        lines.append(f"Unknown parts:      {p.has_unknown_parts}")
        lines.append("")
        lines.append("─" * 60)
        lines.append(" PLAN")
        lines.append("─" * 60)
        lines.append(f"Profile:            {p.profile_name}")
        lines.append(f"Paper:              {p.paper_size}")
        lines.append(f"Scale:              {p.scale}")
        lines.append(f"Views ({len(r.view_specs)}):")
        for vs in r.view_specs:
            lines.append(f"  • {vs.label:<14} kind={vs.view_kind:<8} dir={vs.view_direction:<10} scale={vs.scale}")
        lines.append("")

        # Phase 4: Smart Paper / Smart Scale
        lines.append("─" * 60)
        lines.append(" SMART PAPER & SCALE")
        lines.append("─" * 60)
        if r.scale_optimization:
            lines.append(f"Smart Scale:        enabled (selected {r.scale_optimization.selected_scale} on {r.scale_optimization.selected_paper})")
            lines.append(f"  Candidates tried: {len(r.scale_optimization.candidates)}")
            for c in r.scale_optimization.candidates[:5]:
                status = "✓ accepted" if c.accepted else "✗ rejected"
                lines.append(f"    {c.scale:<8} → {c.paper_result.selected_paper:<3}  {status}")
            if len(r.scale_optimization.candidates) > 5:
                lines.append(f"    ... +{len(r.scale_optimization.candidates) - 5} more")
        elif r.paper_optimization:
            lines.append(f"Smart Paper:        enabled (selected {r.paper_optimization.selected_paper})")
            if r.paper_optimization.scale_hint:
                lines.append(f"  ⚠ {r.paper_optimization.scale_hint} recommended")
            for cr in r.paper_optimization.candidate_reports:
                status = "✓ fits" if cr.fits else "✗ " + cr.reason[:40]
                lines.append(f"    {cr.paper_size:<3}  req={cr.required_width_mm:.0f}×{cr.required_height_mm:.0f}mm  usable={cr.usable_width_mm:.0f}×{cr.usable_height_mm:.0f}mm  {status}")
        else:
            lines.append("Smart Paper/Scale:  disabled (overrides were given)")
        lines.append("")

        # Phase 4: Dimensions
        lines.append("─" * 60)
        lines.append(" DIMENSIONS")
        lines.append("─" * 60)
        lines.append(f"  Overall:          {'✓' if p.dimensions.overall else '✗'}")
        lines.append(f"  Main structural:  {'✓' if p.dimensions.main_structural else '✗'}")
        lines.append(f"  Connection:       {'✓' if p.dimensions.connection else '✗'}")
        lines.append(f"  Hole:             {'✓' if p.dimensions.hole else '✗'}")
        lines.append(f"  Stiffener:        {'✓' if p.dimensions.stiffener else '✗'}")
        lines.append(f"  Plate:            {'✓' if p.dimensions.plate else '✗'}")
        lines.append(f"  Exaggeration mm:  {p.dimensions.exaggeration_threshold_mm}")
        lines.append(f"  Total planned:    {len(r.dimensions)} dimensions")
        lines.append("")

        # Phase 4: Exaggeration
        if r.exaggeration_report:
            er = r.exaggeration_report
            lines.append("─" * 60)
            lines.append(" DIMENSION EXAGGERATION")
            lines.append("─" * 60)
            lines.append(f"  Strong (<{er.decisions[0].paper_value_mm if False else 3}mm):    {er.strong_count}")
            lines.append(f"  Medium:           {er.medium_count}")
            lines.append(f"  Normal:           {er.normal_count}")
            lines.append(f"  None:             {er.none_count}")
            lines.append(f"  Total exag:       {er.exaggerated_count}/{len(r.dimensions)}")
            lines.append("")

        # Phase 4: Placement
        if r.placement_report:
            pr = r.placement_report
            lines.append("─" * 60)
            lines.append(" DIMENSION PLACEMENT")
            lines.append("─" * 60)
            lines.append(f"  Inside:           {pr.inside_count}")
            lines.append(f"  Outside:          {pr.outside_count}")
            lines.append(f"  Stagger:          {pr.stagger_count}")
            lines.append("")

        lines.append("─" * 60)
        lines.append(" MARKS")
        lines.append("─" * 60)
        lines.append(f"  Part marks:       {'✓' if p.marks.part_marks else '✗'}")
        lines.append(f"  Bolt marks:       {'✓' if p.marks.bolt_marks else '✗'}")
        lines.append(f"  Plate-side marks: {', '.join(p.marks.plate_side_mark_prefixes) or '(none)'}")
        lines.append(f"  Grouping:         {'✓' if p.marks.grouping else '✗'} (threshold={p.marks.group_threshold})")

        # Phase 5: Part Mark Generation + Grouping
        if r.part_mark_report:
            pmr = r.part_mark_report
            lines.append("")
            lines.append(f"  Part marks generated: {len(pmr.marks)}")

            if r.mark_grouping_report:
                mgr = r.mark_grouping_report
                lines.append(f"  Mark grouping:       {len(mgr.groups)} groups, "
                             f"{mgr.grouped_out_count} merged, "
                             f"{mgr.standalone_count} standalone, "
                             f"{mgr.final_mark_count} final")
                if mgr.groups:
                    lines.append("    Representative grouped marks:")
                    for g in mgr.groups[:5]:
                        lines.append(f"      • {g.representative.mark}  (×{g.count})")
                    if len(mgr.groups) > 5:
                        lines.append(f"      ... +{len(mgr.groups) - 5} more")

            if r.mark_placement_report:
                mpr = r.mark_placement_report
                lines.append(f"  Mark placement:      {len(mpr.placed)} placed, "
                             f"{mpr.skipped_count} skipped (grouped), "
                             f"{mpr.repositioned_count} repositioned, "
                             f"{mpr.unresolved_count} unresolved")

        # Phase 5: Plate Side Mark report
        if r.plate_side_marks and r.plate_side_marks.marks:
            lines.append("")
            lines.append(f"  Plate-side mark plan ({len(r.plate_side_marks.marks)} marks):")
            for m in r.plate_side_marks.marks[:8]:
                lines.append(f"    {m.part_name:<10} {m.symbol}  w={m.width_mm:.0f}×t={m.thickness_mm:.0f}mm  ({m.reason[:30]})")
            if len(r.plate_side_marks.marks) > 8:
                lines.append(f"    ... +{len(r.plate_side_marks.marks) - 8} more")

        # Phase 5: Bolt Marks
        if r.bolt_mark_report and r.bolt_mark_report.marks:
            lines.append("")
            lines.append(f"  Bolt marks ({len(r.bolt_mark_report.marks)} unique, "
                         f"{r.bolt_mark_report.grouped_count} merged):")
            for m in r.bolt_mark_report.marks[:6]:
                lines.append(f"    • {m.mark}  (D{m.diameter_mm:g}, grade={m.grade})")
            if len(r.bolt_mark_report.marks) > 6:
                lines.append(f"    ... +{len(r.bolt_mark_report.marks) - 6} more")

        # Phase 5: Hole Dimensions
        if r.hole_dimension_report and r.hole_dimension_report.sets:
            hdr = r.hole_dimension_report
            lines.append("")
            lines.append(f"  Hole dimensions ({len(hdr.sets)} unique sets, "
                         f"{len(hdr.all_dimensions)} total, "
                         f"{hdr.duplicates_removed} duplicates removed, "
                         f"{hdr.exaggerated_count} exaggerated):")
            for s in hdr.sets[:5]:
                lines.append(f"    • D{s.diameter_mm:g} ({s.grade}): "
                             f"dia={s.diameter_mm:g}mm, "
                             f"spacing={s.spacing_dimension.model_value_mm:.0f}mm, "
                             f"edge={s.edge_distance_dimension.model_value_mm:.1f}mm")
            if len(hdr.sets) > 5:
                lines.append(f"    ... +{len(hdr.sets) - 5} more")

        lines.append("")

        # Phase 6: Section / Detail Views
        lines.append("─" * 60)
        lines.append(" SECTION & DETAIL VIEWS")
        lines.append("─" * 60)
        if r.section_view_plan:
            svp = r.section_view_plan
            if svp.skipped:
                lines.append(f"  Section views:     skipped ({svp.skip_reason})")
            else:
                lines.append(f"  Section views:     {len(svp.sections)} proposed")
                for s in svp.sections[:5]:
                    lines.append(f"    • {s.label}  at {s.cut_position_normalized*100:.0f}% of length "
                                 f"({s.cut_position_mm:.0f}mm)  — {s.reason[:40]}")
                if len(svp.sections) > 5:
                    lines.append(f"    ... +{len(svp.sections) - 5} more")
        if r.detail_view_plan:
            dvp = r.detail_view_plan
            if dvp.skipped:
                lines.append(f"  Detail views:      skipped ({dvp.skip_reason})")
            else:
                lines.append(f"  Detail views:      {len(dvp.details)} proposed")
                for d in dvp.details[:5]:
                    lines.append(f"    • {d.label}  at {d.center_position_normalized*100:.0f}% of length "
                                 f"({d.center_position_mm:.0f}mm)  zoom={d.zoom_factor}×  — {d.reason[:30]}")
                if len(dvp.details) > 5:
                    lines.append(f"    ... +{len(dvp.details) - 5} more")
        lines.append("")

        # Phase 6: Density Analysis
        if r.density_report:
            dr = r.density_report
            lines.append("─" * 60)
            lines.append(" DRAWING DENSITY")
            lines.append("─" * 60)
            lines.append(f"  Score:             {dr.score:.1f}/100 ({dr.tier})")
            lines.append(f"  Parts contrib:     {dr.breakdown.parts_contribution:.1f}")
            lines.append(f"  Marks contrib:     {dr.breakdown.marks_contribution:.1f}")
            lines.append(f"  Dimensions contrib:{dr.breakdown.dimensions_contribution:.1f}")
            lines.append(f"  Bolts contrib:     {dr.breakdown.bolts_contribution:.1f}")
            lines.append(f"  Views contrib:     {dr.breakdown.views_contribution:.1f}")
            lines.append(f"  Table contrib:     {dr.breakdown.table_contribution:.1f}")
            if dr.recommendations:
                lines.append("  Recommendations:")
                for rec in dr.recommendations:
                    lines.append(f"    → {rec}")
            lines.append("")

        # Phase 6: Layout Optimization
        if r.layout_optimization:
            lo = r.layout_optimization
            m = lo.metrics
            lines.append("─" * 60)
            lines.append(" LAYOUT OPTIMIZATION")
            lines.append("─" * 60)
            lines.append(f"  Quality score:     {m.quality_score:.1f}/100 ({lo.quality_tier})")
            lines.append(f"  Paper usage:       {m.paper_usage_pct:.1f}%")
            lines.append(f"  Empty space:       {m.empty_space_pct:.1f}%")
            lines.append(f"  View overlaps:     {m.view_overlap_count}")
            lines.append(f"  Mark collisions:   {m.mark_collision_count}")
            lines.append(f"  Boundary crossings:{m.crossing_count}")
            if lo.recommendations:
                lines.append("  Recommendations:")
                for rec in lo.recommendations:
                    lines.append(f"    → {rec}")
            lines.append("")

        # Phase 7: Drawing QA
        if r.qa_report:
            qa = r.qa_report
            lines.append("─" * 60)
            lines.append(" DRAWING QA")
            lines.append("─" * 60)
            lines.append(f"  Quality Score:     {qa.quality_score:.1f}% ({qa.tier})")
            lines.append(f"  Summary:           {qa.summary}")
            lines.append(f"  Checks ({len(qa.checks)}):")
            for check in qa.checks:
                icon = "✓" if check.status.value == "pass" else ("⚠" if check.status.value == "warn" else "✗")
                lines.append(f"    {icon} {check.name:<28}  {check.detail[:35]}")
            if qa.warnings:
                lines.append("")
                lines.append(f"  Warnings ({len(qa.warnings)}):")
                for w in qa.warnings[:5]:
                    lines.append(f"    ⚠ {w}")
                if len(qa.warnings) > 5:
                    lines.append(f"    ... +{len(qa.warnings) - 5} more")
            if qa.errors:
                lines.append("")
                lines.append(f"  Errors ({len(qa.errors)}):")
                for e in qa.errors:
                    lines.append(f"    ✗ {e}")
            if qa.recommendations:
                lines.append("")
                lines.append("  QA Recommendations:")
                for rec in qa.recommendations:
                    lines.append(f"    → {rec}")
            lines.append("")

        lines.append(f"Table ({len(r.parts_table.rows) if r.parts_table else 0} rows):")
        if r.parts_table and r.parts_table.rows:
            lines.append(f"  Columns:          {', '.join(r.parts_table.columns)}")
            for row in r.parts_table.rows[:5]:
                lines.append(f"    {row.mark:<10} {row.profile:<14} ×{row.count}  L={row.length_mm:.0f}mm")
            if len(r.parts_table.rows) > 5:
                lines.append(f"    ... and {len(r.parts_table.rows) - 5} more")
        lines.append("")
        lines.append(f"Title Block ({len(r.title_block.values) if r.title_block else 0} fields):")
        if r.title_block:
            for field in r.title_block.fields[:6]:
                val = r.title_block.values.get(field, "")
                lines.append(f"  {field:<22}: {val}")
        lines.append("")
        lines.append("─" * 60)
        lines.append(" STATUS")
        lines.append("─" * 60)
        lines.append(f"Succeeded:         {'✓' if r.succeeded else '✗'}")
        lines.append(f"Tekla Drawing ID:  {r.tekla_drawing_id or '(offline)'}")
        if r.template:
            lines.append(f"Template:          {'OK' if r.template.exists else 'MISSING'} ({r.template.name})")
        if r.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in r.warnings:
                lines.append(f"  ⚠ {w}")
        if r.errors:
            lines.append("")
            lines.append("Errors:")
            for e in r.errors:
                lines.append(f"  ✗ {e}")

        self.result_view.setPlainText("\n".join(lines))
