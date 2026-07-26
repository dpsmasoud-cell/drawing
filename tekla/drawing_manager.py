"""
Drawing Manager.

High-level orchestrator for Tekla drawing operations:
    - Find existing drawing for an assembly (no duplicates)
    - Open existing drawing in Tekla editor
    - Create new assembly drawing
    - Update existing drawing
    - Apply properties (paper, scale, template, title)
    - Add views (front, top, side, section, detail)

The Drawing Manager is the ONLY component that the Drawing Builder
calls for live drawing operations. It internally uses drawing_api.py
for the actual Tekla API calls.

Workflow:
    1. user selects an assembly
    2. DrawingManager.open_or_create(assembly) → returns DrawingHandle
    3. DrawingManager.apply_plan(drawing, plan) → sets paper/scale/template
    4. DrawingManager.add_views(drawing, assembly, view_specs)
    5. DrawingManager.commit(drawing)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from core.drawing_planner import DrawingPlan
from core.logger import get_logger
from tekla import drawing_api
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter

log = get_logger("tekla.drawing_manager")


class DrawingAction(str, Enum):
    """What the DrawingManager did for the requested assembly."""
    CREATED_NEW = "created_new"          # No existing drawing → created new
    OPENED_EXISTING = "opened_existing"  # Found existing → opened it
    UPDATED_EXISTING = "updated_existing"  # Found existing → updated
    FAILED = "failed"                    # Something went wrong
    SKIPPED = "skipped"                  # Dry-run / mock mode


@dataclass
class DrawingHandle:
    """Result of an open_or_create operation."""
    action: DrawingAction
    drawing: Optional[Any] = None      # The Tekla Drawing object (None in mock)
    drawing_mark: str = ""             # e.g. "PG5/1"
    error: str = ""
    is_mock: bool = False
    views_added: List[str] = field(default_factory=list)
    properties_applied: Dict[str, bool] = field(default_factory=dict)

    @property
    def succeeded(self) -> bool:
        return self.action in (
            DrawingAction.CREATED_NEW,
            DrawingAction.OPENED_EXISTING,
            DrawingAction.UPDATED_EXISTING,
        )


class DrawingManager:
    """High-level facade for assembly drawing operations."""

    def __init__(self, adapter: Optional[TeklaAdapter] = None) -> None:
        self.adapter = adapter or TeklaAdapter()

    @property
    def is_mock(self) -> bool:
        return self.adapter.is_mock

    # ------------------------------------------------------------------
    # Open or create drawing
    # ------------------------------------------------------------------
    def open_or_create(
        self,
        snapshot: AssemblySnapshot,
        create_if_missing: bool = True,
        open_in_editor: bool = True,
    ) -> DrawingHandle:
        """
        Find an existing assembly drawing for the snapshot's assembly,
        or create a new one if not found.

        Args:
            snapshot: Assembly snapshot (must have position + raw)
            create_if_missing: If True and no drawing exists, create one
            open_in_editor: If True, open the drawing in Tekla's editor

        Returns:
            DrawingHandle describing the action taken
        """
        position = snapshot.position
        log.info(f"open_or_create for {position} (mock={self.is_mock})")

        if self.is_mock:
            return DrawingHandle(
                action=DrawingAction.SKIPPED,
                drawing_mark=position,
                is_mock=True,
                error="Drawing creation skipped in mock mode",
            )

        # Real Tekla: try to find existing drawing
        existing = drawing_api.find_drawing_for_assembly(position)
        if existing is not None:
            log.info(f"Found existing drawing for {position}")
            if open_in_editor:
                drawing_api.open_drawing(existing)
            return DrawingHandle(
                action=DrawingAction.OPENED_EXISTING,
                drawing=existing,
                drawing_mark=position,
            )

        # No existing drawing — create new one?
        if not create_if_missing:
            return DrawingHandle(
                action=DrawingAction.FAILED,
                drawing_mark=position,
                error=f"No existing drawing for {position} and create_if_missing=False",
            )

        # Create new drawing
        # Need the live assembly object
        assembly = snapshot.raw
        if assembly is None:
            # Try to fetch by identifier
            if snapshot.identifier:
                drawing_obj = drawing_api.create_assembly_drawing_by_identifier(
                    snapshot.identifier
                )
            else:
                log.error(f"Snapshot {position} has no raw assembly and no identifier")
                return DrawingHandle(
                    action=DrawingAction.FAILED,
                    drawing_mark=position,
                    error="No assembly object or identifier available",
                )
        else:
            drawing_obj = drawing_api.create_assembly_drawing(assembly)

        if drawing_obj is None:
            return DrawingHandle(
                action=DrawingAction.FAILED,
                drawing_mark=position,
                error="CreateAssemblyDrawing returned None",
            )

        log.success(f"Created new drawing for {position}")
        if open_in_editor:
            drawing_api.open_drawing(drawing_obj)

        return DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=drawing_obj,
            drawing_mark=position,
        )

    # ------------------------------------------------------------------
    # Apply plan properties
    # ------------------------------------------------------------------
    def apply_plan(
        self,
        handle: DrawingHandle,
        plan: DrawingPlan,
    ) -> Dict[str, bool]:
        """
        Apply the drawing plan's properties (paper, scale, title, template)
        to the given drawing.

        Returns a dict of {property_name: success} for each attempted setting.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("apply_plan skipped (mock mode or no drawing)")
            return {"skipped": True}

        results: Dict[str, bool] = {}
        drawing = handle.drawing

        # Paper size
        if plan.paper_size:
            ok = drawing_api.set_paper_size(drawing, plan.paper_size)
            results["paper_size"] = ok
            if ok:
                log.info(f"Paper size applied: {plan.paper_size}")

        # Scale
        if plan.scale:
            ok = drawing_api.set_scale(drawing, plan.scale)
            results["scale"] = ok
            if ok:
                log.info(f"Scale applied: {plan.scale}")

        # Title (use title_block plan)
        if plan.title_block.enabled:
            title1 = plan.title_block.drawing_title or f"{plan.assembly_type.title()} Assembly"
            ok = drawing_api.set_title(drawing, title1=title1)
            results["title"] = ok
            if ok:
                log.info(f"Title applied: '{title1}'")

        # Template (load from config)
        from core.config import get_config_manager
        cfg = get_config_manager()
        template_path = cfg.get("templates.assembly_template", "")
        if template_path:
            ok = drawing_api.set_template(drawing, template_path)
            results["template"] = ok
            if ok:
                log.info(f"Template applied: {template_path}")
        else:
            results["template"] = False
            log.warning("No template path configured")

        handle.properties_applied = results
        return results

    # ------------------------------------------------------------------
    # Add views
    # ------------------------------------------------------------------
    def add_views(
        self,
        handle: DrawingHandle,
        snapshot: AssemblySnapshot,
        plan: DrawingPlan,
    ) -> List[str]:
        """
        Add the planned views to the drawing.

        Returns a list of view names that were successfully added.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("add_views skipped (mock mode or no drawing)")
            return []

        assembly = snapshot.raw
        if assembly is None:
            log.error("Snapshot has no raw assembly — cannot add views")
            return []

        added: List[str] = []
        scale = plan.scale

        for planned_view in plan.views:
            name = planned_view.name
            view_kind = planned_view.view_kind
            try:
                if name == "FRONT":
                    v = drawing_api.add_front_view(
                        handle.drawing, assembly, scale_str=scale
                    )
                    if v is not None:
                        added.append(name)
                elif name == "TOP":
                    v = drawing_api.add_top_view(
                        handle.drawing, assembly, scale_str=scale,
                        position_mm=(100.0, 100.0),
                    )
                    if v is not None:
                        added.append(name)
                elif name == "SIDE":
                    v = drawing_api.add_side_view(
                        handle.drawing, assembly, scale_str=scale,
                        position_mm=(300.0, 200.0),
                    )
                    if v is not None:
                        added.append(name)
                elif name == "BACK":
                    # BACK view is FRONT with reversed direction
                    v = drawing_api.add_front_view(
                        handle.drawing, assembly, scale_str=scale
                    )
                    if v is not None:
                        added.append(name)
                elif name == "BOTTOM":
                    v = drawing_api.add_top_view(
                        handle.drawing, assembly, scale_str=scale,
                        position_mm=(100.0, 50.0),
                    )
                    if v is not None:
                        added.append(name)
                elif view_kind == "section":
                    # Section views need a cut position — use plan info
                    v = drawing_api.add_section_view(
                        handle.drawing, assembly,
                        cut_position_mm=0.5,
                        label=planned_view.label,
                        scale_str=scale,
                    )
                    if v is not None:
                        added.append(name)
                elif view_kind == "detail":
                    # Detail views need a parent view — skip for now
                    log.warning(
                        f"Detail view '{name}' skipped — needs parent view "
                        "(not yet implemented)"
                    )
                else:
                    log.warning(f"Unknown view type: {name} ({view_kind})")
            except Exception as exc:  # noqa: BLE001
                log.error(f"Failed to add view '{name}': {exc}")

        handle.views_added = added
        log.info(f"Added {len(added)} views: {added}")
        return added

    # ------------------------------------------------------------------
    # Add dimensions (real)
    # ------------------------------------------------------------------
    def add_dimensions(
        self,
        handle: DrawingHandle,
        snapshot: AssemblySnapshot,
        build_result: Any,
    ) -> List[str]:
        """
        Add real Tekla dimensions to the first view of the drawing.

        Uses the planned dimensions from build_result.dimensions.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("add_dimensions skipped (mock mode or no drawing)")
            return []

        from tekla import annotation_api

        # Get the first view (usually FRONT)
        views = drawing_api.list_views(handle.drawing)
        if not views:
            log.error("No views on drawing — cannot add dimensions")
            return []

        view = views[0]
        log.info(f"Adding dimensions to view: {drawing_api.get_view_name(view)}")

        # Build AssemblyInfo for dimension positioning
        assembly_info = self.adapter.get_assembly_info_for_snapshot(snapshot)

        # Create dimensions from the build result's planned dimensions
        created = annotation_api.create_dimensions_for_plan(
            drawing=handle.drawing,
            view=view,
            planned_dimensions=build_result.dimensions,
            assembly_info=assembly_info,
        )

        # Also add hole dimensions if available
        if build_result.hole_dimension_report and build_result.hole_dimension_report.all_dimensions:
            hole_created = annotation_api.create_dimensions_for_plan(
                drawing=handle.drawing,
                view=view,
                planned_dimensions=build_result.hole_dimension_report.all_dimensions,
                assembly_info=assembly_info,
            )
            created.extend(hole_created)

        labels = [d.label for d in build_result.dimensions if hasattr(d, "label")]
        log.info(f"add_dimensions: created {len(created)} real dimensions")
        return labels

    # ------------------------------------------------------------------
    # Add marks (real)
    # ------------------------------------------------------------------
    def add_marks(
        self,
        handle: DrawingHandle,
        snapshot: AssemblySnapshot,
        build_result: Any,
    ) -> List[str]:
        """
        Add real Tekla part marks + bolt marks to the first view.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("add_marks skipped (mock mode or no drawing)")
            return []

        from tekla import annotation_api

        # Get the first view
        views = drawing_api.list_views(handle.drawing)
        if not views:
            log.error("No views on drawing — cannot add marks")
            return []

        view = views[0]

        # Build AssemblyInfo for raw part/bolt objects
        assembly_info = self.adapter.get_assembly_info_for_snapshot(snapshot)
        if assembly_info is None:
            log.error("Could not build AssemblyInfo — cannot add marks")
            return []

        # Create part marks
        part_marks_created = []
        if build_result.part_mark_report:
            part_marks_created = annotation_api.create_marks_for_plan(
                drawing=handle.drawing,
                view=view,
                assembly_info=assembly_info,
                planned_marks=build_result.part_mark_report.marks,
            )

        # Create bolt marks
        bolt_marks_created = []
        if build_result.bolt_mark_report:
            bolt_marks_created = annotation_api.create_bolt_marks_for_plan(
                drawing=handle.drawing,
                view=view,
                assembly_info=assembly_info,
                planned_bolt_marks=build_result.bolt_mark_report.marks,
            )

        total = len(part_marks_created) + len(bolt_marks_created)
        log.info(f"add_marks: created {total} real marks "
                 f"({len(part_marks_created)} part + {len(bolt_marks_created)} bolt)")
        return [m.mark for m in (part_marks_created + bolt_marks_created) if hasattr(m, "mark")]

    # ------------------------------------------------------------------
    # Add section views (real)
    # ------------------------------------------------------------------
    def add_section_views(
        self,
        handle: DrawingHandle,
        snapshot: AssemblySnapshot,
        build_result: Any,
    ) -> List[str]:
        """
        Add real Tekla section views to the drawing.

        Uses the first main view (FRONT) as the parent for sections.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("add_section_views skipped (mock mode or no drawing)")
            return []

        from tekla import annotation_api

        if not build_result.section_view_plan or build_result.section_view_plan.skipped:
            log.info("No section views planned - skipping")
            return []

        if not build_result.section_view_plan.sections:
            log.info("Section view plan has 0 sections - skipping")
            return []

        # Get the first view (FRONT) as parent for sections
        views = drawing_api.list_views(handle.drawing)
        if not views:
            log.error("No views on drawing — cannot add section views")
            return []

        parent_view = views[0]
        assembly = snapshot.raw
        if assembly is None:
            log.error("Snapshot has no raw assembly — cannot add section views")
            return []

        # Get AssemblyInfo for layout
        assembly_info = self.adapter.get_assembly_info_for_snapshot(snapshot)
        scale = build_result.plan.scale if build_result.plan else "1:20"

        created = annotation_api.create_section_views_for_plan(
            drawing=handle.drawing,
            parent_view=parent_view,
            assembly=assembly,
            planned_sections=build_result.section_view_plan.sections,
            assembly_info=assembly_info,
            scale_str=scale,
        )

        labels = [s.label for s in build_result.section_view_plan.sections]
        log.info(f"add_section_views: created {len(created)} section views from {len(labels)} planned")
        return labels

    # ------------------------------------------------------------------
    # Add detail views (real)
    # ------------------------------------------------------------------
    def add_detail_views(
        self,
        handle: DrawingHandle,
        snapshot: AssemblySnapshot,
        build_result: Any,
    ) -> List[str]:
        """
        Add real Tekla detail views to the drawing.

        Uses the first main view (FRONT) as the parent for details.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("add_detail_views skipped (mock mode or no drawing)")
            return []

        from tekla import annotation_api

        if not build_result.detail_view_plan or build_result.detail_view_plan.skipped:
            log.info("No detail views planned - skipping")
            return []

        if not build_result.detail_view_plan.details:
            log.info("Detail view plan has 0 details - skipping")
            return []

        # Get the first view as parent
        views = drawing_api.list_views(handle.drawing)
        if not views:
            log.error("No views on drawing — cannot add detail views")
            return []

        parent_view = views[0]
        assembly = snapshot.raw
        if assembly is None:
            log.error("Snapshot has no raw assembly — cannot add detail views")
            return []

        # Get AssemblyInfo for layout
        assembly_info = self.adapter.get_assembly_info_for_snapshot(snapshot)
        # Detail views use a more zoomed-in scale
        detail_scale = "1:10"  # default; could be derived from plan

        created = annotation_api.create_detail_views_for_plan(
            drawing=handle.drawing,
            parent_view=parent_view,
            assembly=assembly,
            planned_details=build_result.detail_view_plan.details,
            assembly_info=assembly_info,
            scale_str=detail_scale,
        )

        labels = [d.label for d in build_result.detail_view_plan.details]
        log.info(f"add_detail_views: created {len(created)} detail views from {len(labels)} planned")
        return labels

    # ------------------------------------------------------------------
    # Add bolt dimensions (real, enhanced)
    # ------------------------------------------------------------------
    def add_bolt_dimensions(
        self,
        handle: DrawingHandle,
        snapshot: AssemblySnapshot,
    ) -> List[str]:
        """
        Add real Tekla dimensions for all bolt groups (edge + spacing).
        """
        if handle.is_mock or handle.drawing is None:
            log.info("add_bolt_dimensions skipped (mock mode or no drawing)")
            return []

        from tekla import annotation_api

        # Get the first view
        views = drawing_api.list_views(handle.drawing)
        if not views:
            log.error("No views on drawing — cannot add bolt dimensions")
            return []

        view = views[0]

        # Build AssemblyInfo for bolt group data
        assembly_info = self.adapter.get_assembly_info_for_snapshot(snapshot)
        if assembly_info is None:
            log.error("Could not build AssemblyInfo — cannot add bolt dimensions")
            return []

        created = annotation_api.create_all_bolt_dimensions(
            drawing=handle.drawing,
            view=view,
            assembly_info=assembly_info,
            offset_mm=30.0,
        )

        log.info(f"add_bolt_dimensions: created {len(created)} bolt dimensions")
        return [f"bolt_dim_{i}" for i in range(len(created))]

    # ------------------------------------------------------------------
    # Layout optimization (real)
    # ------------------------------------------------------------------
    def optimize_layout(self, handle: DrawingHandle, max_iterations: int = 3) -> dict:
        """
        Run collision detection + repositioning on the drawing.

        Returns a report dict with collisions_found/resolved/remaining.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("optimize_layout skipped (mock mode or no drawing)")
            return {
                "iterations": 0,
                "collisions_found": 0,
                "collisions_resolved": 0,
                "remaining_collisions": 0,
                "skipped": True,
            }

        from tekla import annotation_api

        log.info(f"Optimizing layout (max {max_iterations} iterations)")
        report = annotation_api.optimize_layout(
            drawing=handle.drawing,
            max_iterations=max_iterations,
        )
        log.info(
            f"Layout optimization complete: "
            f"{report['collisions_found']} found, "
            f"{report['collisions_resolved']} resolved, "
            f"{report['remaining_collisions']} remaining"
        )
        return report

    # ------------------------------------------------------------------
    # Drawing validation (real)
    # ------------------------------------------------------------------
    def validate_drawing(self, handle: DrawingHandle) -> dict:
        """
        Validate the drawing content after creation.

        Checks: has_views, has_dimensions, has_marks, no_collisions.

        Returns a dict with valid bool, checks, warnings, errors, counts.
        """
        if handle.is_mock or handle.drawing is None:
            log.info("validate_drawing skipped (mock mode or no drawing)")
            return {
                "valid": True,
                "checks": [],
                "warnings": [],
                "errors": [],
                "view_count": 0,
                "dimension_count": 0,
                "mark_count": 0,
                "collision_count": 0,
                "skipped": True,
            }

        from tekla import annotation_api

        log.info("Validating drawing content")
        result = annotation_api.validate_drawing(handle.drawing)

        if result["valid"]:
            log.success(
                f"Drawing validation PASSED: "
                f"views={result['view_count']}, "
                f"dims={result['dimension_count']}, "
                f"marks={result['mark_count']}, "
                f"collisions={result['collision_count']}"
            )
        else:
            log.error(
                f"Drawing validation FAILED: "
                f"{', '.join(result['errors'])}"
            )

        if result["warnings"]:
            for w in result["warnings"]:
                log.warning(f"  ⚠ {w}")

        return result

    # ------------------------------------------------------------------
    # Commit & finalize
    # ------------------------------------------------------------------
    def commit(self, handle: DrawingHandle) -> bool:
        """Commit all pending changes to the drawing database."""
        if handle.is_mock or handle.drawing is None:
            log.info("commit skipped (mock mode or no drawing)")
            return True
        ok = drawing_api.commit_changes(handle.drawing)
        if ok:
            log.success(f"Drawing committed: {handle.drawing_mark}")
        return ok

    def open_in_editor(self, handle: DrawingHandle) -> bool:
        """Open the drawing in Tekla's drawing editor."""
        if handle.is_mock or handle.drawing is None:
            log.info("open_in_editor skipped (mock mode or no drawing)")
            return True
        return drawing_api.open_drawing(handle.drawing)

    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------
    def run_drawing_diagnostics(self) -> Dict[str, Any]:
        """Run a diagnostic scan of the drawing database."""
        if self.is_mock:
            return {
                "total_drawings": 0,
                "assembly_drawings": 0,
                "single_part_drawings": 0,
                "general_arrangement_drawings": 0,
                "multi_drawings": 0,
                "other_drawings": 0,
                "active_drawing": "",
                "is_mock": True,
                "error": "",
            }
        return drawing_api.run_drawing_diagnostics()


__all__ = [
    "DrawingAction",
    "DrawingHandle",
    "DrawingManager",
]
