"""
Drawing Builder.

Orchestrates the full drawing creation pipeline:
    1. AssemblySnapshot + AssemblyAnalysis
    2. DrawingPlanner.plan(...)
    3. ViewManager.build_view_specs(...)
    4. PartsTableBuilder.build(...)
    5. TitleBlockBuilder.build(...)
    6. TemplateHandler.get_assembly_template(...)
    7. Apply to Tekla (if live) OR return a DrawingBuildResult (for preview)

The Drawing Builder is the ONLY component that talks to Tekla.Structures.Drawing.
All upstream logic works on plain-Python snapshots.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.assembly_analyzer import AssemblyAnalysis, AssemblyAnalyzer
from core.bolt_mark_generator import BoltMarkGenerator, BoltMarkReport
from core.density_analyzer import DensityAnalyzer, DensityReport
from core.detail_view_planner import DetailViewPlanner, DetailViewPlan
from core.dimension_engine import DimensionEngine, PlannedDimension
from core.dimension_exaggeration import ExaggerationEngine, ExaggerationReport
from core.dimension_placement import DimensionPlacementEngine, PlacementReport
from core.drawing_planner import DrawingPlan, DrawingPlanner
from core.hole_dimension_engine import HoleDimensionEngine, HoleDimensionReport
from core.layout_optimizer import LayoutOptimizationResult, LayoutOptimizer
from core.logger import get_logger
from core.mark_generator import MarkGenerator, MarkGenerationReport
from core.mark_grouping import MarkGroupingEngine, MarkGroupingReport
from core.mark_placement import MarkPlacementEngine, MarkPlacementReport
from core.paper_size_optimizer import PaperOptimizationResult, PaperSizeOptimizer
from core.parts_table_builder import PartsTableBuilder, PartsTableSpec
from core.plate_side_mark_engine import PlateSideMarkEngine, PlateSideMarkReport
from core.rule_engine import RuleSet
from core.scale_optimizer import ScaleOptimizationResult, ScaleOptimizer
from core.section_view_planner import SectionViewPlan, SectionViewPlanner
from core.template_handler import TemplateHandler, TemplateInfo
from core.title_block_builder import TitleBlockBuilder, TitleBlockSpec
from core.unknown_prefix_manager import UnknownPrefixManager
from core.drawing_validator import DrawingQA, QAReport
from core.view_manager import ViewManager, ViewSpec
from tekla.tekla_adapter import AssemblySnapshot
from tekla.tekla_connection import TeklaConnection

log = get_logger("core.builder")


@dataclass
class DrawingBuildResult:
    """Output of a DrawingBuilder.run() call - consumed by GUI preview + QA."""
    plan: DrawingPlan
    view_specs: List[ViewSpec] = field(default_factory=list)
    parts_table: Optional[PartsTableSpec] = None
    title_block: Optional[TitleBlockSpec] = None
    template: Optional[TemplateInfo] = None
    # Phase 4 smart-engine outputs
    paper_optimization: Optional[PaperOptimizationResult] = None
    scale_optimization: Optional[ScaleOptimizationResult] = None
    dimensions: List[PlannedDimension] = field(default_factory=list)
    exaggeration_report: Optional[ExaggerationReport] = None
    placement_report: Optional[PlacementReport] = None
    plate_side_marks: Optional[PlateSideMarkReport] = None
    # Phase 5 mark + bolt + hole outputs
    part_mark_report: Optional[MarkGenerationReport] = None
    mark_grouping_report: Optional[MarkGroupingReport] = None
    mark_placement_report: Optional[MarkPlacementReport] = None
    bolt_mark_report: Optional[BoltMarkReport] = None
    hole_dimension_report: Optional[HoleDimensionReport] = None
    # Phase 6 section/detail/density/layout outputs
    section_view_plan: Optional[SectionViewPlan] = None
    detail_view_plan: Optional[DetailViewPlan] = None
    density_report: Optional[DensityReport] = None
    layout_optimization: Optional[LayoutOptimizationResult] = None
    # Phase 7 QA output
    qa_report: Optional[QAReport] = None
    tekla_drawing_id: Optional[str] = None  # populated when applied live
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    succeeded: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan": self.plan.to_dict(),
            "view_specs": [v.to_dict() for v in self.view_specs],
            "parts_table": self.parts_table.to_dict() if self.parts_table else None,
            "title_block": self.title_block.to_dict() if self.title_block else None,
            "template": {
                "name": self.template.name if self.template else "",
                "path": str(self.template.path) if self.template else "",
                "exists": self.template.exists if self.template else False,
            } if self.template else None,
            "paper_optimization": self.paper_optimization.to_dict() if self.paper_optimization else None,
            "scale_optimization": self.scale_optimization.to_dict() if self.scale_optimization else None,
            "dimensions": [d.to_dict() for d in self.dimensions],
            "exaggeration_report": self.exaggeration_report.to_dict() if self.exaggeration_report else None,
            "placement_report": self.placement_report.to_dict() if self.placement_report else None,
            "plate_side_marks": self.plate_side_marks.to_dict() if self.plate_side_marks else None,
            "part_mark_report": self.part_mark_report.to_dict() if self.part_mark_report else None,
            "mark_grouping_report": self.mark_grouping_report.to_dict() if self.mark_grouping_report else None,
            "mark_placement_report": self.mark_placement_report.to_dict() if self.mark_placement_report else None,
            "bolt_mark_report": self.bolt_mark_report.to_dict() if self.bolt_mark_report else None,
            "hole_dimension_report": self.hole_dimension_report.to_dict() if self.hole_dimension_report else None,
            "section_view_plan": self.section_view_plan.to_dict() if self.section_view_plan else None,
            "detail_view_plan": self.detail_view_plan.to_dict() if self.detail_view_plan else None,
            "density_report": self.density_report.to_dict() if self.density_report else None,
            "layout_optimization": self.layout_optimization.to_dict() if self.layout_optimization else None,
            "qa_report": self.qa_report.to_dict() if self.qa_report else None,
            "tekla_drawing_id": self.tekla_drawing_id,
            "warnings": self.warnings,
            "errors": self.errors,
            "succeeded": self.succeeded,
        }


class DrawingBuilder:
    """End-to-end pipeline that turns an assembly into a drawing plan + Tekla drawing."""

    def __init__(
        self,
        connection: Optional[TeklaConnection] = None,
        analyzer: Optional[AssemblyAnalyzer] = None,
        planner: Optional[DrawingPlanner] = None,
    ) -> None:
        self.connection = connection
        self.analyzer = analyzer or AssemblyAnalyzer()
        self.planner = planner or DrawingPlanner()
        self.view_manager = ViewManager()
        self.table_builder = PartsTableBuilder()
        self.title_builder = TitleBlockBuilder()
        self.template_handler = TemplateHandler()
        # Phase 4 smart engines
        self.paper_optimizer = PaperSizeOptimizer(view_manager=self.view_manager)
        self.scale_optimizer = ScaleOptimizer(paper_optimizer=self.paper_optimizer)
        self.dimension_engine = DimensionEngine()
        self.exaggeration_engine_factory = ExaggerationEngine
        self.placement_engine = DimensionPlacementEngine()
        self.plate_side_mark_engine = PlateSideMarkEngine()
        # Phase 5 mark + bolt + hole engines
        self.mark_generator = MarkGenerator()
        self.mark_grouping_engine = MarkGroupingEngine()
        self.mark_placement_engine = MarkPlacementEngine()
        self.bolt_mark_generator = BoltMarkGenerator()
        self.hole_dimension_engine = HoleDimensionEngine()
        # Phase 6 section/detail/density/layout engines
        self.section_view_planner = SectionViewPlanner()
        self.detail_view_planner = DetailViewPlanner()
        self.density_analyzer = DensityAnalyzer()
        self.layout_optimizer = LayoutOptimizer()
        # Phase 7 QA + Unknown Prefix Manager
        self.qa_engine = DrawingQA()
        self.unknown_prefix_manager = UnknownPrefixManager()

    def run(
        self,
        snapshot: AssemblySnapshot,
        analysis: Optional[AssemblyAnalysis] = None,
        profile_name: Optional[str] = None,
        paper_override: Optional[str] = None,
        scale_override: Optional[str] = None,
        apply_to_tekla: bool = True,
        smart_paper: bool = True,
        smart_scale: bool = True,
    ) -> DrawingBuildResult:
        """Build a drawing for the given snapshot."""
        log.info(f"DrawingBuilder.run() for {snapshot.position}")

        # 1. Analyze (if not provided)
        if analysis is None:
            analysis = self.analyzer.analyze(snapshot)

        # 2. Plan (initial - may use profile defaults for paper/scale)
        plan = self.planner.plan(
            snapshot=snapshot,
            analysis=analysis,
            profile_name=profile_name,
            paper_override=paper_override,
            scale_override=scale_override,
        )

        # 2b. Phase 4: Smart Paper + Smart Scale (unless overrides were given)
        paper_opt_result: Optional[PaperOptimizationResult] = None
        scale_opt_result: Optional[ScaleOptimizationResult] = None

        if smart_scale and scale_override is None:
            # Let scale optimizer pick the largest scale that fits
            scale_opt_result = self.scale_optimizer.optimize(
                plan=plan,
                preferred_max_paper="A1",
                preferred_min_scale="1:100",
                paper_sizes_mm=plan.ruleset.paper_sizes if plan.ruleset else None,
            )
            plan.scale = scale_opt_result.selected_scale
            plan.paper_size = scale_opt_result.selected_paper
            log.info(
                f"Smart Scale: {scale_opt_result.selected_scale} on "
                f"{scale_opt_result.selected_paper}"
            )
        elif smart_paper and paper_override is None:
            # Only run paper optimizer (scale is fixed by user/profile)
            paper_opt_result = self.paper_optimizer.optimize(
                plan=plan,
                scale=plan.scale,
                paper_sizes_mm=plan.ruleset.paper_sizes if plan.ruleset else None,
            )
            plan.paper_size = paper_opt_result.selected_paper
            if paper_opt_result.scale_hint == "scale_down":
                log.warning(
                    f"Smart Paper: even A1 doesn't fit at {plan.scale} - "
                    "consider enabling smart_scale"
                )
            else:
                log.info(f"Smart Paper: {paper_opt_result.selected_paper}")

        # 3. Build view specs at the final paper size + scale
        ruleset = plan.ruleset
        paper_w, paper_h = self._paper_dimensions(ruleset, plan.paper_size)
        view_specs = self.view_manager.build_view_specs(
            planned_views=plan.views,
            paper_width_mm=paper_w,
            paper_height_mm=paper_h,
            scale=plan.scale,
            title_block_enabled=plan.title_block.enabled,
            table_enabled=plan.table.enabled,
        )

        # 3b. Phase 4: Dimension Engine + Exaggeration + Placement
        dimensions = self.dimension_engine.build(analysis, plan, plan.scale)
        exag_engine = ExaggerationEngine.from_plan(plan.dimensions, scaling_mode="paper")
        exag_report = exag_engine.evaluate(dimensions)
        placement_report = self.placement_engine.evaluate(dimensions)

        # Cache for _apply_to_tekla (Phase F: dimensions + marks)
        self._last_dimensions = dimensions
        self._last_exaggeration_engine = exag_engine

        # 3c. Phase 4: Plate Side Mark Engine
        plate_side_marks = self.plate_side_mark_engine.evaluate(
            analysis=analysis,
            mark_plan=plan.marks,
            dimensions=dimensions,
        )

        # 3d. Phase 5: Part Mark Generation + Grouping + Placement
        part_mark_report = self.mark_generator.generate(analysis, plan.marks)
        mark_grouping_report = self.mark_grouping_engine.evaluate(
            part_mark_report.marks, plan.marks,
        )
        # Apply grouped suffix to representative marks
        for group in mark_grouping_report.groups:
            group.representative.mark = self.mark_grouping_engine.format_grouped_mark(
                group.representative.mark, group.count,
            )
        mark_placement_report = self.mark_placement_engine.evaluate(
            marks=part_mark_report.marks,
            view_specs=view_specs,
            plan=plan,
            paper_width_mm=paper_w,
            paper_height_mm=paper_h,
        )

        # Cache for _apply_to_tekla (Phase F: marks)
        self._last_part_mark_report = part_mark_report

        # 3e. Phase 5: Bolt Mark Generation
        bolt_mark_report = self.bolt_mark_generator.generate(analysis, plan.marks)

        # Cache for _apply_to_tekla (Phase F: bolt marks)
        self._last_bolt_mark_report = bolt_mark_report

        # 3f. Phase 5: Hole Dimension Engine (de-duplicated + smart exaggeration)
        hole_dimension_report = self.hole_dimension_engine.build(
            analysis=analysis,
            plan=plan,
            scale=plan.scale,
            exaggeration_engine=exag_engine,
        )

        # Cache for _apply_to_tekla (Phase F: hole dimensions)
        self._last_hole_dimension_report = hole_dimension_report

        # 3g. Phase 6: Section View Planner
        # Get section rules from ruleset (DrawingPlan doesn't store them directly)
        section_rules = plan.ruleset.section_view_rules if plan.ruleset else None
        if section_rules is None:
            from core.rule_engine import SectionViewRule
            section_rules = SectionViewRule()
        section_view_plan = self.section_view_planner.plan(
            analysis=analysis,
            section_rules=section_rules,
            overall_length_mm=analysis.overall_length_mm,
        )

        # Cache for _apply_to_tekla (Phase G: section views)
        self._last_section_view_plan = section_view_plan

        # 3h. Phase 6: Detail View Planner
        detail_rules = plan.ruleset.detail_view_rules if plan.ruleset else None
        if detail_rules is None:
            from core.rule_engine import DetailViewRule
            detail_rules = DetailViewRule()
        detail_view_plan = self.detail_view_planner.plan(
            analysis=analysis,
            detail_rules=detail_rules,
            overall_length_mm=analysis.overall_length_mm,
        )

        # Cache for _apply_to_tekla (Phase G: detail views)
        self._last_detail_view_plan = detail_view_plan

        # 3i. Phase 6: Density Analysis
        density_report = self.density_analyzer.analyze(
            analysis=analysis,
            plan=plan,
            dimensions_count=len(dimensions) + len(hole_dimension_report.all_dimensions),
            marks_final_count=mark_grouping_report.final_mark_count,
            sections_count=len(section_view_plan.sections),
            details_count=len(detail_view_plan.details),
        )

        # 3j. Phase 6: Layout Optimizer (refines view specs in place)
        layout_optimization = self.layout_optimizer.optimize(
            view_specs=view_specs,
            mark_placement=mark_placement_report,
            plan=plan,
            paper_width_mm=paper_w,
            paper_height_mm=paper_h,
        )
        # Replace view_specs with optimized versions
        view_specs = layout_optimization.optimized_view_specs

        # 4. Build parts table
        parts_table = self.table_builder.build(analysis, plan.table)

        # 5. Build title block
        title_block = self.title_builder.build(
            analysis=analysis,
            plan=plan.title_block,
            scale=plan.scale,
            profile_name=plan.profile_name,
        )

        # 6. Load template
        template = self.template_handler.get_assembly_template()
        if not template.exists:
            log.warning(f"Template missing: {template.name} - drawing will still be planned")

        # 7. Apply to Tekla (if connected & requested)
        result = DrawingBuildResult(
            plan=plan,
            view_specs=view_specs,
            parts_table=parts_table,
            title_block=title_block,
            template=template,
            paper_optimization=paper_opt_result,
            scale_optimization=scale_opt_result,
            dimensions=dimensions,
            exaggeration_report=exag_report,
            placement_report=placement_report,
            plate_side_marks=plate_side_marks,
            part_mark_report=part_mark_report,
            mark_grouping_report=mark_grouping_report,
            mark_placement_report=mark_placement_report,
            bolt_mark_report=bolt_mark_report,
            hole_dimension_report=hole_dimension_report,
            section_view_plan=section_view_plan,
            detail_view_plan=detail_view_plan,
            density_report=density_report,
            layout_optimization=layout_optimization,
        )

        # Phase 7: Run QA audit on the result so far
        result.qa_report = self.qa_engine.audit(result)

        # Phase 7: Record any unknown prefixes for the Unknown Prefix Manager
        if plan.has_unknown_parts and result.part_mark_report:
            from core.part_classifier import PartCategory
            for m in result.part_mark_report.marks:
                if m.category == PartCategory.UNKNOWN:
                    self.unknown_prefix_manager.record_prefix(
                        prefix=m.part_prefix,
                        sample_part=m.part_name,
                    )

        if apply_to_tekla and self._is_live():
            try:
                drawing_id = self._apply_to_tekla(
                    plan=plan,
                    view_specs=view_specs,
                    parts_table=parts_table,
                    title_block=title_block,
                    template=template,
                    snapshot=snapshot,
                )
                result.tekla_drawing_id = drawing_id
                result.succeeded = drawing_id is not None
            except Exception as exc:  # noqa: BLE001
                log.error(f"Tekla drawing creation failed: {exc}")
                result.errors.append(f"Tekla: {exc}")
                result.succeeded = False
        else:
            # Mock / preview mode - mark as "planned successfully"
            result.succeeded = True
            result.warnings.append(
                "Drawing plan built in offline mode - apply_to_tekla skipped."
            )

        if result.succeeded:
            log.success(
                f"Drawing built for {snapshot.position}: "
                f"views={len(view_specs)} table_rows={len(parts_table.rows) if parts_table else 0} "
                f"title_fields={len(title_block.values) if title_block else 0}"
            )
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _paper_dimensions(self, ruleset: Optional[RuleSet], paper_size: str) -> tuple[float, float]:
        if ruleset and paper_size in ruleset.paper_sizes:
            p = ruleset.paper_sizes[paper_size]
            return float(p["width_mm"]), float(p["height_mm"])
        # Fallback hardcoded
        defaults = {
            "A4": (210.0, 297.0),
            "A3": (297.0, 420.0),
            "A2": (420.0, 594.0),
            "A1": (594.0, 841.0),
        }
        return defaults.get(paper_size, (210.0, 297.0))

    def _is_live(self) -> bool:
        if self.connection is None:
            return False
        info = self.connection.info
        return info.status.value == "connected" and not info.is_mock

    def _apply_to_tekla(
        self,
        plan: DrawingPlan,
        view_specs: List[ViewSpec],
        parts_table: PartsTableSpec,
        title_block: TitleBlockSpec,
        template: TemplateInfo,
        snapshot: AssemblySnapshot,
    ) -> Optional[str]:
        """
        Create or open a real Tekla Assembly Drawing and apply the plan.

        12-step pipeline:
            1.  Find or create the assembly drawing (no duplicates)
            2.  Apply paper size, scale, title, template
            3.  Add the planned views (Front / Top / Side)
            4.  Add real dimensions (overall, height, edge, hole)
            5.  Add real part marks + bolt marks
            6.  Add real bolt dimensions (edge + spacing per group)
            7.  Add real section views (with cut plane)
            8.  Add real detail views (with boundary)
            9.  Layout optimization (collision detection + repositioning)
            10. Drawing validation (views, dims, marks, collisions)
            11. Commit changes
            12. Final status

        Returns the drawing's mark string on success, or None on failure.
        """
        from tekla.drawing_manager import DrawingManager, DrawingAction

        # Lazy-init the drawing manager (only when actually needed)
        if not hasattr(self, "_drawing_manager") or self._drawing_manager is None:
            self._drawing_manager = DrawingManager(adapter=None)

        # 1. Find or create drawing
        log.info(f"[1/12] Open or create drawing for {snapshot.position}")
        handle = self._drawing_manager.open_or_create(
            snapshot=snapshot,
            create_if_missing=True,
            open_in_editor=True,
        )

        if not handle.succeeded:
            log.error(f"Drawing open/create failed: {handle.error}")
            return None

        if handle.action == DrawingAction.CREATED_NEW:
            log.success(f"[1/12] Created new drawing for {snapshot.position}")
        elif handle.action == DrawingAction.OPENED_EXISTING:
            log.info(f"[1/12] Opened existing drawing for {snapshot.position}")

        # 2. Apply plan properties (paper, scale, title, template)
        log.info(f"[2/12] Apply plan properties (paper={plan.paper_size}, scale={plan.scale})")
        prop_results = self._drawing_manager.apply_plan(handle, plan)
        for prop, ok in prop_results.items():
            status = "✓" if ok else "✗"
            log.info(f"  {status} {prop}")

        # 3. Add views
        log.info(f"[3/12] Add {len(plan.views)} planned views")
        added_views = self._drawing_manager.add_views(handle, snapshot, plan)
        log.info(f"[3/12] Added {len(added_views)} views: {added_views}")

        # 4. Add dimensions
        log.info("[4/12] Add real dimensions")
        temp_result = DrawingBuildResult(plan=plan, dimensions=self._last_dimensions)
        dim_labels = self._drawing_manager.add_dimensions(handle, snapshot, temp_result)
        log.info(f"[4/12] Added dimensions: {len(dim_labels)}")

        # 5. Add marks (part marks + bolt marks)
        log.info("[5/12] Add real marks")
        temp_result.part_mark_report = self._last_part_mark_report
        temp_result.bolt_mark_report = self._last_bolt_mark_report
        temp_result.hole_dimension_report = self._last_hole_dimension_report
        mark_labels = self._drawing_manager.add_marks(handle, snapshot, temp_result)
        log.info(f"[5/12] Added marks: {len(mark_labels)}")

        # 6. Add bolt dimensions (enhanced: edge + spacing per bolt group)
        log.info("[6/12] Add real bolt dimensions")
        bolt_dim_labels = self._drawing_manager.add_bolt_dimensions(handle, snapshot)
        log.info(f"[6/12] Added bolt dimensions: {len(bolt_dim_labels)}")

        # 7. Add section views (with cut plane)
        log.info("[7/12] Add real section views")
        full_result = DrawingBuildResult(
            plan=plan,
            dimensions=self._last_dimensions,
            section_view_plan=self._last_section_view_plan,
            detail_view_plan=self._last_detail_view_plan,
        )
        section_labels = self._drawing_manager.add_section_views(handle, snapshot, full_result)
        log.info(f"[7/12] Added section views: {section_labels}")

        # 8. Add detail views (with boundary)
        log.info("[8/12] Add real detail views")
        detail_labels = self._drawing_manager.add_detail_views(handle, snapshot, full_result)
        log.info(f"[8/12] Added detail views: {detail_labels}")

        # 9. Layout optimization (collision detection + repositioning)
        log.info("[9/12] Layout optimization (collision detection)")
        layout_report = self._drawing_manager.optimize_layout(handle, max_iterations=3)
        log.info(
            f"[9/12] Layout: {layout_report.get('collisions_found', 0)} found, "
            f"{layout_report.get('collisions_resolved', 0)} resolved, "
            f"{layout_report.get('remaining_collisions', 0)} remaining"
        )

        # 10. Drawing validation
        log.info("[10/12] Drawing validation")
        validation = self._drawing_manager.validate_drawing(handle)
        if validation.get("valid"):
            log.success(
                f"[10/12] Validation PASSED: "
                f"views={validation.get('view_count', 0)}, "
                f"dims={validation.get('dimension_count', 0)}, "
                f"marks={validation.get('mark_count', 0)}, "
                f"collisions={validation.get('collision_count', 0)}"
            )
        else:
            log.warning(f"[10/12] Validation issues: {validation.get('errors', [])}")
        for w in validation.get("warnings", []):
            log.warning(f"  ⚠ {w}")

        # 11. Commit changes
        log.info("[11/12] Commit drawing changes")
        ok = self._drawing_manager.commit(handle)
        if not ok:
            log.error("[11/12] Commit failed")
            return None

        # 12. Final status
        log.success(f"[12/12] Drawing ready: {handle.drawing_mark}")
        return handle.drawing_mark


__all__ = ["DrawingBuildResult", "DrawingBuilder"]
