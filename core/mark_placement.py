"""
Smart Mark Placement Engine.

Resolves mark collisions on the drawing by repositioning marks so they
don't overlap with each other, dimensions, the table, the title block,
or the paper edge.

Algorithm (greedy + iterated):
    1. Assign each mark an initial paper-space anchor based on its
       part's view (which view shows this part? we use the FRONT view
       as the default since most parts are visible there).
    2. Build a collision grid: each mark occupies a small rectangle
       (~25mm × 8mm on paper).
    3. Walk marks in order. For each mark, check collisions against
       already-placed marks + reserved areas (table, title block).
    4. If collision, try up to N reposition offsets (right, left, up, down)
       — accept the first that doesn't collide.
    5. If all offsets fail, mark as "unresolved" (QA will warn).

Outputs a PlacementReport. Marks that were merged by the Grouping engine
are skipped (grouped=True).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from core.drawing_planner import DrawingPlan
from core.logger import get_logger
from core.mark_generator import PlannedPartMark
from core.view_manager import (
    DEFAULT_MARGIN_MM,
    TABLE_AREA_MM,
    TITLE_BLOCK_AREA_MM,
    ViewSpec,
)

log = get_logger("core.mark_placement")


# Mark visual footprint on paper (mm) — approx text width × height
MARK_WIDTH_MM = 22.0
MARK_HEIGHT_MM = 7.0

# Offsets tried when a collision is detected (in mm)
REPOSITION_OFFSETS: List[Tuple[float, float]] = [
    (12.0, 0.0),    # right
    (-12.0, 0.0),   # left
    (0.0, 10.0),    # up
    (0.0, -10.0),   # down
    (24.0, 0.0),    # far right
    (-24.0, 0.0),   # far left
    (0.0, 20.0),    # far up
    (0.0, -20.0),   # far down
]


@dataclass
class PlacedMark:
    """A mark with its final paper-space position."""
    part_name: str
    mark: str
    x_mm: float
    y_mm: float
    width_mm: float = MARK_WIDTH_MM
    height_mm: float = MARK_HEIGHT_MM
    grouped: bool = False
    group_count: int = 1
    repositioned: bool = False
    unresolved: bool = False
    view_name: str = ""

    def to_dict(self) -> dict:
        return {
            "part_name": self.part_name,
            "mark": self.mark,
            "x_mm": self.x_mm,
            "y_mm": self.y_mm,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
            "grouped": self.grouped,
            "group_count": self.group_count,
            "repositioned": self.repositioned,
            "unresolved": self.unresolved,
            "view_name": self.view_name,
        }


@dataclass
class MarkPlacementReport:
    placed: List[PlacedMark] = field(default_factory=list)
    skipped_count: int = 0       # grouped-out marks
    repositioned_count: int = 0  # marks that needed an offset
    unresolved_count: int = 0    # marks that couldn't be placed without collision
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "placed": [p.to_dict() for p in self.placed],
            "skipped_count": self.skipped_count,
            "repositioned_count": self.repositioned_count,
            "unresolved_count": self.unresolved_count,
            "notes": self.notes,
        }


class MarkPlacementEngine:
    """Resolves mark collisions on the drawing."""

    def evaluate(
        self,
        marks: List[PlannedPartMark],
        view_specs: List[ViewSpec],
        plan: DrawingPlan,
        paper_width_mm: float,
        paper_height_mm: float,
    ) -> MarkPlacementReport:
        placed: List[PlacedMark] = []
        skipped = 0
        repositioned = 0
        unresolved = 0

        # Build reserved rectangles: table + title block + paper margins
        reserved = self._build_reserved_rects(plan, paper_width_mm, paper_height_mm)

        # Build a map of view_name -> view_spec for initial anchor placement
        view_map = {vs.name: vs for vs in view_specs}
        # Default view: first main view (usually FRONT)
        default_view = next(
            (vs for vs in view_specs if vs.view_kind == "main"),
            view_specs[0] if view_specs else None,
        )

        for m in marks:
            # Skip marks that were grouped-out
            if m.grouped:
                skipped += 1
                continue

            # Pick the view this mark belongs to
            view_spec = view_map.get(m.view_name) or default_view
            if view_spec is None:
                # No views — place at paper origin
                initial_x = DEFAULT_MARGIN_MM
                initial_y = DEFAULT_MARGIN_MM
                view_name = ""
            else:
                # Initial anchor: center of the view (will be repositioned if collision)
                initial_x = view_spec.x_mm + view_spec.width_mm / 2
                initial_y = view_spec.y_mm + view_spec.height_mm / 2
                view_name = view_spec.name

            placed_mark = PlacedMark(
                part_name=m.part_name,
                mark=m.mark,
                x_mm=initial_x,
                y_mm=initial_y,
                grouped=False,
                group_count=m.group_count,
                view_name=view_name,
            )

            # Check for collisions
            if self._has_collision(placed_mark, placed, reserved, paper_width_mm, paper_height_mm):
                # Try repositioning
                resolved = False
                for dx, dy in REPOSITION_OFFSETS:
                    placed_mark.x_mm = initial_x + dx
                    placed_mark.y_mm = initial_y + dy
                    if not self._has_collision(placed_mark, placed, reserved, paper_width_mm, paper_height_mm):
                        placed_mark.repositioned = True
                        repositioned += 1
                        resolved = True
                        break
                if not resolved:
                    placed_mark.unresolved = True
                    unresolved += 1
                    log.warning(f"Could not resolve mark collision for {m.mark}")

            placed.append(placed_mark)

        log.info(
            f"Mark placement: {len(placed)} placed, "
            f"{skipped} skipped (grouped), "
            f"{repositioned} repositioned, "
            f"{unresolved} unresolved"
        )

        return MarkPlacementReport(
            placed=placed,
            skipped_count=skipped,
            repositioned_count=repositioned,
            unresolved_count=unresolved,
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @staticmethod
    def _build_reserved_rects(
        plan: DrawingPlan,
        paper_w: float,
        paper_h: float,
    ) -> List[Tuple[float, float, float, float]]:
        """Build a list of (x, y, w, h) rectangles that marks cannot enter."""
        rects: List[Tuple[float, float, float, float]] = []
        # Paper margin (top, left, right, bottom strips)
        rects.append((0.0, 0.0, DEFAULT_MARGIN_MM, paper_h))                      # left margin
        rects.append((paper_w - DEFAULT_MARGIN_MM, 0.0, DEFAULT_MARGIN_MM, paper_h))  # right margin
        rects.append((0.0, 0.0, paper_w, DEFAULT_MARGIN_MM))                      # top margin
        # Table area (bottom-left)
        if plan.table.enabled:
            tx = DEFAULT_MARGIN_MM
            ty = paper_h - DEFAULT_MARGIN_MM - TABLE_AREA_MM[1]
            rects.append((tx, ty, TABLE_AREA_MM[0], TABLE_AREA_MM[1]))
        # Title block area (bottom-right)
        if plan.title_block.enabled:
            tbx = paper_w - DEFAULT_MARGIN_MM - TITLE_BLOCK_AREA_MM[0]
            tby = paper_h - DEFAULT_MARGIN_MM - TITLE_BLOCK_AREA_MM[1]
            rects.append((tbx, tby, TITLE_BLOCK_AREA_MM[0], TITLE_BLOCK_AREA_MM[1]))
        return rects

    @staticmethod
    def _has_collision(
        candidate: PlacedMark,
        placed: List[PlacedMark],
        reserved: List[Tuple[float, float, float, float]],
        paper_w: float,
        paper_h: float,
    ) -> bool:
        # Out of paper
        if (candidate.x_mm < DEFAULT_MARGIN_MM or
            candidate.y_mm < DEFAULT_MARGIN_MM or
            candidate.x_mm + candidate.width_mm > paper_w - DEFAULT_MARGIN_MM or
            candidate.y_mm + candidate.height_mm > paper_h - DEFAULT_MARGIN_MM):
            return True

        # Reserved areas
        for rx, ry, rw, rh in reserved:
            if not (candidate.x_mm + candidate.width_mm <= rx or
                    rx + rw <= candidate.x_mm or
                    candidate.y_mm + candidate.height_mm <= ry or
                    ry + rh <= candidate.y_mm):
                return True

        # Other placed marks
        for p in placed:
            if not (candidate.x_mm + candidate.width_mm <= p.x_mm or
                    p.x_mm + p.width_mm <= candidate.x_mm or
                    candidate.y_mm + candidate.height_mm <= p.y_mm or
                    p.y_mm + p.height_mm <= candidate.y_mm):
                return True

        return False


__all__ = [
    "MARK_WIDTH_MM",
    "MARK_HEIGHT_MM",
    "REPOSITION_OFFSETS",
    "PlacedMark",
    "MarkPlacementReport",
    "MarkPlacementEngine",
]
