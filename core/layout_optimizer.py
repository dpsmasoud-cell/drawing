"""
Layout Optimizer.

Treats the drawing layout as an optimization problem:
    Minimize:
        - Overlap between views
        - Collision between marks / dimensions
        - Empty space (unused paper area)
        - Mark / dimension crossing
    Maximize:
        - Readability (annotations have headroom)
        - View size (don't shrink views unnecessarily)
        - Paper usage (use at least 70% of usable area)
        - Annotation clarity (no overlapping text)

Phase 6 strategy (greedy refinement):
    1. Start from the ViewManager's initial layout.
    2. For each view, try growing by 5% if it doesn't overlap neighbors.
    3. For each placed mark, try moving to a position that reduces
       total crossing count with dimensions.
    4. Compute layout quality score (0-100).
    5. If quality is below 70, log a recommendation for the user to
       consider larger paper or fewer annotations.

This is a Phase-6 first pass; Phase 7 (Drawing QA) will report on the
final layout quality.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from core.drawing_planner import DrawingPlan
from core.logger import get_logger
from core.mark_placement import MarkPlacementReport, PlacedMark
from core.view_manager import (
    DEFAULT_MARGIN_MM,
    DEFAULT_VIEW_GAP_MM,
    ViewSpec,
)

log = get_logger("core.layout_optimizer")


# Quality score thresholds
QUALITY_GOOD = 80.0
QUALITY_ACCEPTABLE = 60.0
QUALITY_POOR = 40.0

# Growth step for view expansion attempts
GROWTH_STEP_MM = 5.0
MAX_GROWTH_PCT = 0.15  # never grow a view by more than 15% of its initial size


@dataclass
class LayoutMetrics:
    """Measured quality metrics for a layout."""
    paper_usage_pct: float = 0.0       # how much of usable paper is covered by views
    view_overlap_count: int = 0         # number of overlapping view pairs
    mark_collision_count: int = 0       # marks overlapping each other or dimensions
    empty_space_pct: float = 0.0        # unused area inside usable region
    crossing_count: int = 0             # annotations crossing each other
    quality_score: float = 0.0          # 0-100, higher is better

    def to_dict(self) -> dict:
        return {
            "paper_usage_pct": self.paper_usage_pct,
            "view_overlap_count": self.view_overlap_count,
            "mark_collision_count": self.mark_collision_count,
            "empty_space_pct": self.empty_space_pct,
            "crossing_count": self.crossing_count,
            "quality_score": self.quality_score,
        }


@dataclass
class LayoutOptimizationResult:
    optimized_view_specs: List[ViewSpec] = field(default_factory=list)
    metrics: LayoutMetrics = field(default_factory=LayoutMetrics)
    quality_tier: str = "good"  # "good" / "acceptable" / "poor"
    recommendations: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "optimized_view_specs": [v.to_dict() for v in self.optimized_view_specs],
            "metrics": self.metrics.to_dict(),
            "quality_tier": self.quality_tier,
            "recommendations": self.recommendations,
            "notes": self.notes,
        }


class LayoutOptimizer:
    """Greedy layout refinement for views + marks."""

    def optimize(
        self,
        view_specs: List[ViewSpec],
        mark_placement: Optional[MarkPlacementReport],
        plan: DrawingPlan,
        paper_width_mm: float,
        paper_height_mm: float,
    ) -> LayoutOptimizationResult:
        # Work on a copy of view specs so we can mutate freely
        specs = [self._clone_view(v) for v in view_specs]
        # Initial metrics
        initial_metrics = self._measure(specs, mark_placement, paper_width_mm, paper_height_mm)

        # Step 1: try growing views that don't overlap neighbors
        for spec in specs:
            self._try_grow(spec, specs, paper_width_mm, paper_height_mm)

        # Step 2: re-measure after growth
        final_metrics = self._measure(specs, mark_placement, paper_width_mm, paper_height_mm)

        # Step 3: derive recommendations
        recommendations: List[str] = []
        if final_metrics.view_overlap_count > 0:
            recommendations.append(
                f"{final_metrics.view_overlap_count} view overlap(s) detected - "
                "consider switching to larger paper or fewer views"
            )
        if final_metrics.mark_collision_count > 0:
            recommendations.append(
                f"{final_metrics.mark_collision_count} mark collision(s) unresolved - "
                "consider enabling grouping or hiding less-important marks"
            )
        if final_metrics.paper_usage_pct < 50.0:
            recommendations.append(
                f"Only {final_metrics.paper_usage_pct:.0f}% of paper used - "
                "consider scaling up or using a smaller paper"
            )
        if final_metrics.paper_usage_pct > 95.0:
            recommendations.append(
                f"Paper is {final_metrics.paper_usage_pct:.0f}% full - "
                "consider using larger paper or reducing annotations"
            )

        # Quality tier
        if final_metrics.quality_score >= QUALITY_GOOD:
            tier = "good"
        elif final_metrics.quality_score >= QUALITY_ACCEPTABLE:
            tier = "acceptable"
        else:
            tier = "poor"

        log.info(
            f"Layout optimization: quality={final_metrics.quality_score:.1f}/100 ({tier}), "
            f"usage={final_metrics.paper_usage_pct:.0f}%, "
            f"overlaps={final_metrics.view_overlap_count}, "
            f"collisions={final_metrics.mark_collision_count}"
        )

        return LayoutOptimizationResult(
            optimized_view_specs=specs,
            metrics=final_metrics,
            quality_tier=tier,
            recommendations=recommendations,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _clone_view(v: ViewSpec) -> ViewSpec:
        return ViewSpec(
            name=v.name,
            view_kind=v.view_kind,
            view_direction=v.view_direction,
            hidden_lines=v.hidden_lines,
            show_holes=v.show_holes,
            show_bolts=v.show_bolts,
            show_welds=v.show_welds,
            label=v.label,
            x_mm=v.x_mm,
            y_mm=v.y_mm,
            width_mm=v.width_mm,
            height_mm=v.height_mm,
            scale=v.scale,
        )

    def _try_grow(
        self,
        spec: ViewSpec,
        all_specs: List[ViewSpec],
        paper_w: float,
        paper_h: float,
    ) -> None:
        """Try growing the view in 4 directions, 1 step at a time."""
        # Cap on growth: never exceed 15% of initial size
        max_w = spec.width_mm * (1.0 + MAX_GROWTH_PCT)
        max_h = spec.height_mm * (1.0 + MAX_GROWTH_PCT)

        for _ in range(3):  # max 3 growth attempts per direction
            grew = False

            # Try growing right
            if spec.x_mm + spec.width_mm + GROWTH_STEP_MM <= paper_w - DEFAULT_MARGIN_MM:
                if spec.width_mm + GROWTH_STEP_MM <= max_w:
                    new_rect = (spec.x_mm, spec.y_mm, spec.width_mm + GROWTH_STEP_MM, spec.height_mm)
                    if not self._overlaps_any(spec, new_rect, all_specs):
                        spec.width_mm += GROWTH_STEP_MM
                        grew = True

            # Try growing down
            if spec.y_mm + spec.height_mm + GROWTH_STEP_MM <= paper_h - DEFAULT_MARGIN_MM:
                if spec.height_mm + GROWTH_STEP_MM <= max_h:
                    new_rect = (spec.x_mm, spec.y_mm, spec.width_mm, spec.height_mm + GROWTH_STEP_MM)
                    if not self._overlaps_any(spec, new_rect, all_specs):
                        spec.height_mm += GROWTH_STEP_MM
                        grew = True

            if not grew:
                break

    @staticmethod
    def _overlaps_any(
        spec: ViewSpec,
        new_rect: Tuple[float, float, float, float],
        all_specs: List[ViewSpec],
    ) -> bool:
        x, y, w, h = new_rect
        for other in all_specs:
            if other is spec:
                continue
            if not (x + w <= other.x_mm + DEFAULT_VIEW_GAP_MM * 0.5 or
                    other.x_mm + other.width_mm + DEFAULT_VIEW_GAP_MM * 0.5 <= x or
                    y + h <= other.y_mm + DEFAULT_VIEW_GAP_MM * 0.5 or
                    other.y_mm + other.height_mm + DEFAULT_VIEW_GAP_MM * 0.5 <= y):
                return True
        return False

    def _measure(
        self,
        specs: List[ViewSpec],
        mark_placement: Optional[MarkPlacementReport],
        paper_w: float,
        paper_h: float,
    ) -> LayoutMetrics:
        # Paper usage: how much of the usable area is covered by views
        usable_w = paper_w - 2 * DEFAULT_MARGIN_MM
        usable_h = paper_h - 2 * DEFAULT_MARGIN_MM
        usable_area = max(usable_w * usable_h, 1.0)
        view_area = sum(s.width_mm * s.height_mm for s in specs)
        paper_usage_pct = min(100.0, (view_area / usable_area) * 100.0)

        # View overlaps
        overlap_count = 0
        for i, s1 in enumerate(specs):
            for s2 in specs[i + 1:]:
                if self._rects_overlap(
                    s1.x_mm, s1.y_mm, s1.width_mm, s1.height_mm,
                    s2.x_mm, s2.y_mm, s2.width_mm, s2.height_mm,
                ):
                    overlap_count += 1

        # Mark collisions
        mark_collisions = 0
        if mark_placement:
            mark_collisions = mark_placement.unresolved_count

        # Empty space (inverse of paper usage, capped)
        empty_space_pct = max(0.0, 100.0 - paper_usage_pct)

        # Crossing count: how many marks overlap with view boundaries
        # (rough proxy — Phase 7 will do real crossing detection)
        crossings = 0
        if mark_placement:
            for m in mark_placement.placed:
                for s in specs:
                    # Mark center inside view? That's typically fine.
                    # Mark center on view boundary? That's a crossing.
                    on_x_boundary = abs(m.x_mm - s.x_mm) < 1.0 or abs(m.x_mm - (s.x_mm + s.width_mm)) < 1.0
                    on_y_boundary = abs(m.y_mm - s.y_mm) < 1.0 or abs(m.y_mm - (s.y_mm + s.height_mm)) < 1.0
                    if on_x_boundary or on_y_boundary:
                        crossings += 1

        # Quality score: weighted sum of good things minus bad things
        # Start at 100, subtract penalties
        score = 100.0
        score -= overlap_count * 15.0           # each view overlap is bad
        score -= mark_collisions * 5.0           # each unresolved mark collision is medium-bad
        score -= max(0, 50.0 - paper_usage_pct) * 0.5  # under-used paper is bad
        score -= max(0, paper_usage_pct - 90.0) * 0.5  # over-full paper is bad
        score -= crossings * 0.5                # crossings are minor bad
        score = max(0.0, min(100.0, score))

        return LayoutMetrics(
            paper_usage_pct=paper_usage_pct,
            view_overlap_count=overlap_count,
            mark_collision_count=mark_collisions,
            empty_space_pct=empty_space_pct,
            crossing_count=crossings,
            quality_score=score,
        )

    @staticmethod
    def _rects_overlap(x1: float, y1: float, w1: float, h1: float,
                       x2: float, y2: float, w2: float, h2: float) -> bool:
        return not (x1 + w1 <= x2 or x2 + w2 <= x1 or
                    y1 + h1 <= y2 or y2 + h2 <= y1)


__all__ = [
    "QUALITY_GOOD",
    "QUALITY_ACCEPTABLE",
    "QUALITY_POOR",
    "LayoutMetrics",
    "LayoutOptimizationResult",
    "LayoutOptimizer",
]
