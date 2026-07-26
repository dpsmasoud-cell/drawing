"""
Smart Scale Optimizer.

Selects the LARGEST scale (e.g. 1:5 is largest, 1:100 is smallest) that
allows the entire drawing layout to fit on the smallest acceptable paper.

Algorithm:
    1. Try the largest scale (1:5)
    2. For each scale, walk paper sizes A4 → A1 via PaperSizeOptimizer
    3. If any paper fits → record (scale, paper) candidate
    4. Pick the largest scale whose smallest-fitting paper is acceptable
    5. If no scale fits at the user's preferred max paper, return the
       smallest scale at the largest paper

Inputs:
    - DrawingPlan (from Drawing Planner)
    - preferred_max_paper (default A1) - the largest paper the user is
      willing to use. The optimizer prefers scales that fit on smaller
      papers, but will go up to this cap if needed.
    - preferred_min_scale (default 1:100) - never go smaller than this.

Output: ScaleOptimizationResult with selected (scale, paper) and a full
list of candidate (scale, paper) pairs that were tried.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from core.drawing_planner import DrawingPlan
from core.logger import get_logger
from core.paper_size_optimizer import (
    PAPER_ORDER,
    PaperOptimizationResult,
    PaperSizeOptimizer,
)

log = get_logger("core.scale_optimizer")


# Scale strings sorted from LARGEST (1:5) to SMALLEST (1:100)
SCALE_ORDER_LARGEST_FIRST = [
    "1:5", "1:10", "1:15", "1:20", "1:25", "1:30",
    "1:40", "1:50", "1:75", "1:100",
]


@dataclass
class ScaleCandidate:
    scale: str
    paper_result: PaperOptimizationResult
    accepted: bool  # True if this scale fits on any paper ≤ preferred_max_paper

    def to_dict(self) -> dict:
        return {
            "scale": self.scale,
            "paper_result": self.paper_result.to_dict(),
            "accepted": self.accepted,
        }


@dataclass
class ScaleOptimizationResult:
    selected_scale: str
    selected_paper: str
    selected_width_mm: float
    selected_height_mm: float
    candidates: List[ScaleCandidate] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "selected_scale": self.selected_scale,
            "selected_paper": self.selected_paper,
            "selected_width_mm": self.selected_width_mm,
            "selected_height_mm": self.selected_height_mm,
            "candidates": [c.to_dict() for c in self.candidates],
            "notes": self.notes,
        }


class ScaleOptimizer:
    """Picks the largest scale that fits the drawing on the smallest paper."""

    def __init__(self, paper_optimizer: Optional[PaperSizeOptimizer] = None) -> None:
        self.paper_optimizer = paper_optimizer or PaperSizeOptimizer()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def optimize(
        self,
        plan: DrawingPlan,
        preferred_max_paper: str = "A1",
        preferred_min_scale: str = "1:100",
        scale_options: Optional[List[str]] = None,
        paper_sizes_mm: Optional[dict] = None,
    ) -> ScaleOptimizationResult:
        scales = scale_options or SCALE_ORDER_LARGEST_FIRST
        # Honour the user's minimum-scale floor
        if preferred_min_scale in scales:
            min_idx = scales.index(preferred_min_scale)
            scales = scales[: min_idx + 1]

        preferred_max_idx = PAPER_ORDER.index(preferred_max_paper) if preferred_max_paper in PAPER_ORDER else len(PAPER_ORDER) - 1

        candidates: List[ScaleCandidate] = []

        for scale in scales:
            paper_result = self.paper_optimizer.optimize(
                plan=plan,
                scale=scale,
                paper_sizes_mm=paper_sizes_mm,
            )
            # Determine if this (scale, paper) is acceptable
            if paper_result.scale_hint == "scale_down":
                # Even A1 didn't fit at this scale → not acceptable
                accepted = False
            else:
                # Check the paper is within user's preferred max
                paper_idx = PAPER_ORDER.index(paper_result.selected_paper) if paper_result.selected_paper in PAPER_ORDER else len(PAPER_ORDER) - 1
                accepted = paper_idx <= preferred_max_idx

            candidates.append(ScaleCandidate(
                scale=scale,
                paper_result=paper_result,
                accepted=accepted,
            ))

            if accepted:
                log.info(
                    f"Scale selected: {scale} on paper {paper_result.selected_paper} "
                    f"({paper_result.selected_width_mm:.0f}x{paper_result.selected_height_mm:.0f}mm)"
                )
                return ScaleOptimizationResult(
                    selected_scale=scale,
                    selected_paper=paper_result.selected_paper,
                    selected_width_mm=paper_result.selected_width_mm,
                    selected_height_mm=paper_result.selected_height_mm,
                    candidates=candidates,
                )

        # Nothing fit even at the smallest scale — return the last (smallest scale, largest paper)
        last = candidates[-1] if candidates else None
        if last is None:
            # Edge case: empty scale list
            return ScaleOptimizationResult(
                selected_scale="1:100",
                selected_paper="A1",
                selected_width_mm=594.0,
                selected_height_mm=841.0,
                notes=["No scales were evaluated - using defaults"],
            )

        log.warning(
            f"No scale fits at preferred_max_paper={preferred_max_paper}. "
            f"Returning smallest scale {last.scale} on {last.paper_result.selected_paper}."
        )
        return ScaleOptimizationResult(
            selected_scale=last.scale,
            selected_paper=last.paper_result.selected_paper,
            selected_width_mm=last.paper_result.selected_width_mm,
            selected_height_mm=last.paper_result.selected_height_mm,
            candidates=candidates,
            notes=[f"No scale fits within preferred_max_paper={preferred_max_paper}"],
        )


__all__ = [
    "SCALE_ORDER_LARGEST_FIRST",
    "ScaleCandidate",
    "ScaleOptimizationResult",
    "ScaleOptimizer",
]
