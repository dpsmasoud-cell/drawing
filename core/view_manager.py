"""
View Manager.

Translates the list of PlannedView objects from the Drawing Planner into
concrete Tekla View definitions. Uses Tekla's native View capabilities
(View, ViewBase, ViewView, etc.) when running live, and produces a
serializable view-spec list when running headless (for the preview and tests).

Tekla 2024 API summary:
    - Tekla.Structures.Drawing.View
    - Tekla.Structures.Drawing.View.ViewTypes
    - Tekla.Structures.Drawing.ViewHandler
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from core.drawing_planner import PlannedView
from core.logger import get_logger

log = get_logger("core.view_manager")


# ----------------------------------------------------------------------
# Serializable view spec (used by both Tekla path and preview path)
# ----------------------------------------------------------------------
@dataclass
class ViewSpec:
    """Concrete view definition consumed by the Drawing Builder."""
    name: str
    view_kind: str           # main | section | detail
    view_direction: str      # FRONT / SIDE / TOP / SECTION_A / DETAIL_A
    hidden_lines: bool
    show_holes: bool
    show_bolts: bool
    show_welds: bool
    label: str

    # Paper-space placement (in mm, relative to paper top-left)
    x_mm: float = 0.0
    y_mm: float = 0.0
    width_mm: float = 100.0
    height_mm: float = 100.0

    # Scale string ("1:20") — if None, inherits from drawing
    scale: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "view_kind": self.view_kind,
            "view_direction": self.view_direction,
            "hidden_lines": self.hidden_lines,
            "show_holes": self.show_holes,
            "show_bolts": self.show_bolts,
            "show_welds": self.show_welds,
            "label": self.label,
            "x_mm": self.x_mm,
            "y_mm": self.y_mm,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
            "scale": self.scale,
        }


# ----------------------------------------------------------------------
# Default paper-space layout grid
# ----------------------------------------------------------------------
# Standard margin (mm) inside the paper frame
DEFAULT_MARGIN_MM = 20.0
# Spacing between adjacent views
DEFAULT_VIEW_GAP_MM = 15.0
# Title block area at bottom-right
TITLE_BLOCK_AREA_MM = (180.0, 50.0)
# Parts table area at bottom (next to title block)
TABLE_AREA_MM = (180.0, 80.0)


class ViewManager:
    """
    Converts PlannedView list -> ViewSpec list with paper-space coordinates.
    Layout strategy (Phase 3 - simple grid; Phase 6 will replace with Layout Optimizer):
        - FRONT view: top-left, full width
        - TOP view: below FRONT
        - SIDE view: right of FRONT
        - SECTION views: below TOP, in a row
        - DETAIL views: right of SIDE, in a column
    """

    def build_view_specs(
        self,
        planned_views: List[PlannedView],
        paper_width_mm: float,
        paper_height_mm: float,
        scale: str,
        title_block_enabled: bool = True,
        table_enabled: bool = True,
    ) -> List[ViewSpec]:
        # Reserve bottom strip for table + title block
        bottom_strip = 0.0
        if table_enabled:
            bottom_strip = max(bottom_strip, TABLE_AREA_MM[1])
        if title_block_enabled:
            bottom_strip = max(bottom_strip, TITLE_BLOCK_AREA_MM[1])
        bottom_strip += DEFAULT_MARGIN_MM

        usable_w = paper_width_mm - 2 * DEFAULT_MARGIN_MM
        usable_h = paper_height_mm - DEFAULT_MARGIN_MM - bottom_strip

        # Categorize views
        main_views = [v for v in planned_views if v.view_kind == "main"]
        section_views = [v for v in planned_views if v.view_kind == "section"]
        detail_views = [v for v in planned_views if v.view_kind == "detail"]

        # Reserve 30% of usable area for annotation headroom (dimensions, marks)
        # so the Paper Optimizer has room to fit annotations around the views.
        # The Paper Optimizer adds its own density-based headroom on top of this,
        # so the two together give enough space for dense layouts.
        ANNOTATION_RESERVE = 0.30
        view_w = usable_w * (1.0 - ANNOTATION_RESERVE)
        view_h = usable_h * (1.0 - ANNOTATION_RESERVE)

        specs: List[ViewSpec] = []

        # Place main views: FRONT top-left, SIDE top-right, TOP below FRONT
        # using the annotation-reserved dimensions
        main_w = view_w
        main_h = view_h
        if len(main_views) >= 2:
            # FRONT and SIDE share top row; TOP takes second row
            top_count = min(2, len(main_views))
            each_w = (main_w - DEFAULT_VIEW_GAP_MM) / top_count
            top_h = (main_h - DEFAULT_VIEW_GAP_MM) / 2 if len(main_views) > 2 else main_h
            bottom_h = main_h - top_h - DEFAULT_VIEW_GAP_MM if len(main_views) > 2 else 0.0

            for i, pv in enumerate(main_views[:2]):
                specs.append(ViewSpec(
                    name=pv.name,
                    view_kind=pv.view_kind,
                    view_direction=pv.view_direction,
                    hidden_lines=pv.hidden_lines,
                    show_holes=pv.show_holes,
                    show_bolts=pv.show_bolts,
                    show_welds=pv.show_welds,
                    label=pv.label,
                    x_mm=DEFAULT_MARGIN_MM + i * (each_w + DEFAULT_VIEW_GAP_MM),
                    y_mm=DEFAULT_MARGIN_MM,
                    width_mm=each_w,
                    height_mm=top_h,
                    scale=pv.scale_override or scale,
                ))
            if len(main_views) > 2:
                # TOP view spans full width below
                for pv in main_views[2:]:
                    specs.append(ViewSpec(
                        name=pv.name,
                        view_kind=pv.view_kind,
                        view_direction=pv.view_direction,
                        hidden_lines=pv.hidden_lines,
                        show_holes=pv.show_holes,
                        show_bolts=pv.show_bolts,
                        show_welds=pv.show_welds,
                        label=pv.label,
                        x_mm=DEFAULT_MARGIN_MM,
                        y_mm=DEFAULT_MARGIN_MM + top_h + DEFAULT_VIEW_GAP_MM,
                        width_mm=main_w,
                        height_mm=bottom_h,
                        scale=pv.scale_override or scale,
                    ))
        elif len(main_views) == 1:
            pv = main_views[0]
            specs.append(ViewSpec(
                name=pv.name,
                view_kind=pv.view_kind,
                view_direction=pv.view_direction,
                hidden_lines=pv.hidden_lines,
                show_holes=pv.show_holes,
                show_bolts=pv.show_bolts,
                show_welds=pv.show_welds,
                label=pv.label,
                x_mm=DEFAULT_MARGIN_MM,
                y_mm=DEFAULT_MARGIN_MM,
                width_mm=main_w,
                height_mm=main_h,
                scale=pv.scale_override or scale,
            ))

        # Place section views in a row below the main views (Phase 6 will refine)
        if section_views:
            y_offset = DEFAULT_MARGIN_MM + main_h + DEFAULT_VIEW_GAP_MM
            # Use a portion of the bottom area
            sec_w = (usable_w - DEFAULT_VIEW_GAP_MM * (len(section_views) - 1)) / len(section_views)
            sec_h = max(40.0, bottom_strip - DEFAULT_MARGIN_MM - DEFAULT_VIEW_GAP_MM)
            for i, pv in enumerate(section_views):
                specs.append(ViewSpec(
                    name=pv.name,
                    view_kind=pv.view_kind,
                    view_direction=pv.view_direction,
                    hidden_lines=pv.hidden_lines,
                    show_holes=pv.show_holes,
                    show_bolts=pv.show_bolts,
                    show_welds=pv.show_welds,
                    label=pv.label,
                    x_mm=DEFAULT_MARGIN_MM + i * (sec_w + DEFAULT_VIEW_GAP_MM),
                    y_mm=y_offset,
                    width_mm=sec_w,
                    height_mm=sec_h,
                    scale=pv.scale_override or scale,
                ))

        # Detail views placed in a column to the right of SIDE (Phase 6 will refine)
        # For Phase 3 we skip detailed placement — Layout Optimizer (Phase 6) handles it.
        for pv in detail_views:
            specs.append(ViewSpec(
                name=pv.name,
                view_kind=pv.view_kind,
                view_direction=pv.view_direction,
                hidden_lines=pv.hidden_lines,
                show_holes=pv.show_holes,
                show_bolts=pv.show_bolts,
                show_welds=pv.show_welds,
                label=pv.label,
                x_mm=DEFAULT_MARGIN_MM,
                y_mm=DEFAULT_MARGIN_MM,
                width_mm=60.0,
                height_mm=60.0,
                scale=pv.scale_override or scale,
            ))

        log.info(f"Built {len(specs)} view specs (paper={paper_width_mm:.0f}x{paper_height_mm:.0f}mm, scale={scale})")
        return specs

    # ------------------------------------------------------------------
    # Tekla live view creation (called only when Tekla is connected)
    # ------------------------------------------------------------------
    def apply_to_tekla(self, view_specs: List[ViewSpec], drawing: Any) -> List[Any]:
        """
        Create Tekla Views on the given drawing using the ViewSpec list.

        TODO: adjust to Tekla 2024 API - use Tekla.Structures.Drawing.View
        and ViewHandler.AddView(...). The exact API surface depends on the
        Tekla Structures 2024 service release; test on a live model.
        """
        created: List[Any] = []
        try:
            # from Tekla.Structures.Drawing import View, ViewBase
            # for spec in view_specs:
            #     view = View(...)
            #     drawing.Add(view)
            #     created.append(view)
            log.warning(
                "apply_to_tekla() not yet wired to live Tekla API - "
                "use # TODO: adjust to Tekla 2024 API in production."
            )
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create views in Tekla: {exc}")
        return created


__all__ = [
    "ViewSpec",
    "ViewManager",
    "DEFAULT_MARGIN_MM",
    "DEFAULT_VIEW_GAP_MM",
    "TITLE_BLOCK_AREA_MM",
    "TABLE_AREA_MM",
]
