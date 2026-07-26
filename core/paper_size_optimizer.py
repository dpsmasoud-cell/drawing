"""
Smart Paper Size Optimizer.

Selects the smallest paper size (A4 → A3 → A2 → A1) that fits the entire
drawing layout — not just the model bounding box, but the FULL set of:
    - All planned views (with their paper-space rects)
    - Dimensions (estimated per view)
    - Marks (estimated per view)
    - Parts table (TABLE_AREA_MM)
    - Title block (TITLE_BLOCK_AREA_MM)
    - Margins (DEFAULT_MARGIN_MM) on all sides
    - View spacing (DEFAULT_VIEW_GAP_MM)
    - Protected areas (regions reserved by Tekla for tables, etc.)
    - Annotation density (extra margin for dense layouts)

Algorithm:
    1. Try A4
    2. Build view specs at the requested scale
    3. Compute annotation density score (parts + bolts + dimensions + marks)
    4. If views + table + title block fit inside the usable area
       with adequate annotation headroom → accept A4
    5. Else try A3 → A2 → A1
    6. If nothing fits at the requested scale, return A1 + a "scale_down_hint"
       flag so the Scale Optimizer can step in.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from core.drawing_planner import DrawingPlan, PlannedView
from core.logger import get_logger
from core.view_manager import (
    DEFAULT_MARGIN_MM,
    DEFAULT_VIEW_GAP_MM,
    TABLE_AREA_MM,
    TITLE_BLOCK_AREA_MM,
    ViewManager,
    ViewSpec,
)

log = get_logger("core.paper_optimizer")


# Ordered from smallest to largest
PAPER_ORDER = ["A4", "A3", "A2", "A1"]

# Hardcoded fallback dimensions (used when RuleSet not available)
FALLBACK_PAPER_SIZES_MM = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "A2": (420.0, 594.0),
    "A1": (594.0, 841.0),
}

# Per-paper density multiplier — bigger paper tolerates denser annotation
# without becoming unreadable. These are heuristic constants calibrated
# against typical Tekla assembly drawings.
DENSITY_TOLERANCE = {
    "A4": 1.0,
    "A3": 1.4,
    "A2": 1.9,
    "A1": 2.6,
}


@dataclass
class PaperFitReport:
    """Result of a fit check for one paper size."""
    paper_size: str
    paper_width_mm: float
    paper_height_mm: float
    usable_width_mm: float
    usable_height_mm: float
    required_width_mm: float
    required_height_mm: float
    fits: bool
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "paper_size": self.paper_size,
            "paper_width_mm": self.paper_width_mm,
            "paper_height_mm": self.paper_height_mm,
            "usable_width_mm": self.usable_width_mm,
            "usable_height_mm": self.usable_height_mm,
            "required_width_mm": self.required_width_mm,
            "required_height_mm": self.required_height_mm,
            "fits": self.fits,
            "reason": self.reason,
        }


@dataclass
class PaperOptimizationResult:
    selected_paper: str
    selected_width_mm: float
    selected_height_mm: float
    scale_hint: Optional[str] = None  # "scale_down" if even A1 doesn't fit
    candidate_reports: List[PaperFitReport] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "selected_paper": self.selected_paper,
            "selected_width_mm": self.selected_width_mm,
            "selected_height_mm": self.selected_height_mm,
            "scale_hint": self.scale_hint,
            "candidate_reports": [r.to_dict() for r in self.candidate_reports],
            "notes": self.notes,
        }


class PaperSizeOptimizer:
    """Selects the smallest paper that fits the full drawing layout."""

    def __init__(self, view_manager: Optional[ViewManager] = None) -> None:
        self.view_manager = view_manager or ViewManager()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def optimize(
        self,
        plan: DrawingPlan,
        scale: str,
        paper_sizes_mm: Optional[dict] = None,
        prefer_larger_when_close: bool = False,
    ) -> PaperOptimizationResult:
        """
        Walk A4 → A1 and pick the first paper that fits the layout at the
        given scale. Returns a PaperOptimizationResult.

        If even A1 doesn't fit, sets scale_hint='scale_down' so the caller
        can drop to a smaller scale and retry.

        `paper_sizes_mm` can be either:
            - {"A4": (210, 297), ...}    (tuple of floats)
            - {"A4": {"width_mm": 210, "height_mm": 297}, ...}  (RuleSet style)
        """
        sizes_mm = self._normalize_paper_sizes(paper_sizes_mm)
        reports: List[PaperFitReport] = []

        for paper in PAPER_ORDER:
            if paper not in sizes_mm:
                continue
            w_mm, h_mm = sizes_mm[paper]
            report = self._check_fit(plan, scale, paper, w_mm, h_mm)
            reports.append(report)
            if report.fits:
                log.info(
                    f"Paper selected: {paper} "
                    f"({w_mm:.0f}x{h_mm:.0f}mm, required={report.required_width_mm:.0f}x"
                    f"{report.required_height_mm:.0f}mm) at scale={scale}"
                )
                return PaperOptimizationResult(
                    selected_paper=paper,
                    selected_width_mm=w_mm,
                    selected_height_mm=h_mm,
                    candidate_reports=reports,
                )

        # Nothing fit — return the largest paper + scale-down hint
        largest = PAPER_ORDER[-1]
        w_mm, h_mm = sizes_mm.get(largest, FALLBACK_PAPER_SIZES_MM[largest])
        log.warning(
            f"No paper size fits at scale={scale}. Returning {largest} with scale-down hint."
        )
        return PaperOptimizationResult(
            selected_paper=largest,
            selected_width_mm=w_mm,
            selected_height_mm=h_mm,
            scale_hint="scale_down",
            candidate_reports=reports,
            notes=[f"No paper fits at {scale} - reduce scale and retry"],
        )

    @staticmethod
    def _normalize_paper_sizes(paper_sizes_mm: Optional[dict]) -> dict:
        """Normalize RuleSet-style dicts into tuples."""
        if not paper_sizes_mm:
            return dict(FALLBACK_PAPER_SIZES_MM)
        normalized: dict = {}
        for k, v in paper_sizes_mm.items():
            if isinstance(v, (tuple, list)) and len(v) == 2:
                normalized[k] = (float(v[0]), float(v[1]))
            elif isinstance(v, dict):
                w = float(v.get("width_mm", 0))
                h = float(v.get("height_mm", 0))
                if w and h:
                    normalized[k] = (w, h)
            else:
                continue
        return normalized

    # ------------------------------------------------------------------
    # Fit check for one paper size
    # ------------------------------------------------------------------
    def _check_fit(
        self,
        plan: DrawingPlan,
        scale: str,
        paper_size: str,
        paper_w_mm: float,
        paper_h_mm: float,
    ) -> PaperFitReport:
        # Compute usable area (paper minus margins + bottom strip for table/title)
        bottom_strip = 0.0
        if plan.table.enabled:
            bottom_strip = max(bottom_strip, TABLE_AREA_MM[1])
        if plan.title_block.enabled:
            bottom_strip = max(bottom_strip, TITLE_BLOCK_AREA_MM[1])
        bottom_strip += DEFAULT_MARGIN_MM

        usable_w = paper_w_mm - 2 * DEFAULT_MARGIN_MM
        usable_h = paper_h_mm - DEFAULT_MARGIN_MM - bottom_strip

        # Build view specs at this paper size to find required bounding box
        view_specs = self.view_manager.build_view_specs(
            planned_views=plan.views,
            paper_width_mm=paper_w_mm,
            paper_height_mm=paper_h_mm,
            scale=scale,
            title_block_enabled=plan.title_block.enabled,
            table_enabled=plan.table.enabled,
        )

        # Required width = max width of any view row in the layout
        # Required height = total height of all view rows + gaps
        # (ViewManager already reserves 30% for annotation when sizing views,
        #  so we don't add additional headroom here — just the density scaling
        #  to give dense layouts a little more breathing room.)
        if not view_specs:
            required_w = 0.0
            required_h = 0.0
        else:
            # Width = widest single view in any row
            max_view_w = max(s.width_mm for s in view_specs)
            # Look at views sharing the same row (same y_mm range) and sum widths
            # For our simple grid layout, the top row has up to 2 views side-by-side,
            # and the second row (if any) spans the full width.
            # Easiest: required_width = sum of widths of views whose y_mm is in the
            # top row + the gap between them.
            top_row = sorted(
                [s for s in view_specs if s.view_kind == "main" and s.y_mm < 100],
                key=lambda s: s.x_mm,
            )
            if len(top_row) >= 2:
                required_w = (top_row[-1].x_mm + top_row[-1].width_mm) - top_row[0].x_mm
            else:
                required_w = max_view_w

            # Height: from topmost view edge to bottommost view edge
            min_y = min(s.y_mm for s in view_specs)
            max_y = max(s.y_mm + s.height_mm for s in view_specs)
            required_h = max_y - min_y

        # Light density scaling (Paper Optimizer's own contribution on top of
        # the 30% already reserved by ViewManager). Capped at +20%.
        density_factor = self._density_factor(plan)
        tolerance_mult = DENSITY_TOLERANCE.get(paper_size, 1.0)
        scale_up = min(1.20, 1.0 + (density_factor - 1.0) * 0.3 / tolerance_mult)
        required_w *= scale_up
        required_h *= scale_up

        # Sanity check: the actual assembly geometry at the given scale must
        # also fit inside the largest single view box. Otherwise the model
        # would be clipped — which means we need a smaller scale.
        scale_factor = self._scale_to_factor(scale)
        # Use the largest of overall_length/width/height to find the dominant
        # dimension. We allow the geometry to slightly exceed the view box
        # (Tekla will scale-to-fit), so use a 1.5x tolerance.
        largest_dim_mm = max(plan.overall_length_mm, plan.overall_width_mm, plan.overall_height_mm)
        largest_dim_on_paper_mm = largest_dim_mm / scale_factor

        # The largest view box (single view width or height, whichever larger)
        if view_specs:
            largest_view_w = max(s.width_mm for s in view_specs)
            largest_view_h = max(s.height_mm for s in view_specs)
            largest_view_dim = max(largest_view_w, largest_view_h)
        else:
            largest_view_dim = 0.0

        # If the scaled model doesn't fit in the largest view box (with 50%
        # tolerance for Tekla's auto-fit), mark as not fitting
        geometry_fits = largest_dim_on_paper_mm <= largest_view_dim * 1.5

        fits = required_w <= usable_w and required_h <= usable_h and geometry_fits
        reason = ""
        if not fits:
            if not geometry_fits:
                reason = (
                    f"assembly geometry {largest_dim_on_paper_mm:.0f}mm on paper "
                    f"exceeds largest view {largest_view_dim:.0f}mm at scale {scale}"
                )
            elif required_w > usable_w and required_h > usable_h:
                reason = f"width and height exceed usable area ({required_w:.0f}x{required_h:.0f} > {usable_w:.0f}x{usable_h:.0f})"
            elif required_w > usable_w:
                reason = f"width exceeds usable area ({required_w:.0f} > {usable_w:.0f})"
            else:
                reason = f"height exceeds usable area ({required_h:.0f} > {usable_h:.0f})"

        return PaperFitReport(
            paper_size=paper_size,
            paper_width_mm=paper_w_mm,
            paper_height_mm=paper_h_mm,
            usable_width_mm=usable_w,
            usable_height_mm=usable_h,
            required_width_mm=required_w,
            required_height_mm=required_h,
            fits=fits,
            reason=reason,
        )

    # ------------------------------------------------------------------
    # Density factor (heuristic)
    # ------------------------------------------------------------------
    @staticmethod
    def _density_factor(plan: DrawingPlan) -> float:
        """
        Higher density = more annotations relative to view area.
        Returns a multiplier ≥ 1.0; denser layouts need more headroom.
        """
        # Each part adds ~0.5 dimension + 1 mark. Each bolt adds ~0.2 dimension.
        # Stiffeners add their own dimensions. Plates add plate-side marks.
        base = 1.0
        base += plan.part_count * 0.02
        base += plan.bolt_count * 0.01
        base += plan.stiffener_count * 0.03
        base += plan.plate_count * 0.02
        # Unknown parts add QA labels (extra clutter)
        if plan.has_unknown_parts:
            base += 0.2
        # Number of planned views adds inter-view gaps
        base += max(0, len(plan.views) - 2) * 0.05
        return max(1.0, base)

    @staticmethod
    def _scale_to_factor(scale: str) -> float:
        """'1:20' -> 20.0"""
        try:
            _, denom = scale.split(":")
            return float(denom)
        except (ValueError, AttributeError):
            return 20.0  # safe default


__all__ = [
    "PAPER_ORDER",
    "FALLBACK_PAPER_SIZES_MM",
    "DENSITY_TOLERANCE",
    "PaperFitReport",
    "PaperOptimizationResult",
    "PaperSizeOptimizer",
]
