"""
Drawing Density Analyzer.

Computes a density score (0-100) for the planned drawing based on:
    - Parts count
    - Marks count (after grouping)
    - Dimensions count
    - Bolts count
    - Views count
    - Tables count

Score tiers:
    0-60   Low      (no action needed)
    60-80  Medium   (consider increasing paper or adding detail view)
    80-100 High     (must increase paper, reduce marks, add detail/section view)

The analyzer also produces actionable recommendations based on which
input factors are driving the density up.

Output: DensityReport consumed by Drawing Builder + QA.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.drawing_planner import DrawingPlan
from core.logger import get_logger
from core.mark_grouping import MarkGroupingReport

log = get_logger("core.density")


# Density tier thresholds (from default_rules.json)
TIER_LOW_MAX = 60
TIER_MEDIUM_MAX = 80
TIER_HIGH_MAX = 100

# Per-component contribution weights (heuristic, calibrated to land
# typical plate-girder drawings around 60-80 density)
WEIGHT_PART = 1.5
WEIGHT_MARK = 2.5       # marks are the biggest clutter source
WEIGHT_DIMENSION = 1.8
WEIGHT_BOLT = 0.5
WEIGHT_VIEW = 3.0
WEIGHT_TABLE = 4.0      # tables take fixed space


@dataclass
class DensityBreakdown:
    parts_contribution: float = 0.0
    marks_contribution: float = 0.0
    dimensions_contribution: float = 0.0
    bolts_contribution: float = 0.0
    views_contribution: float = 0.0
    table_contribution: float = 0.0

    def to_dict(self) -> dict:
        return {
            "parts_contribution": self.parts_contribution,
            "marks_contribution": self.marks_contribution,
            "dimensions_contribution": self.dimensions_contribution,
            "bolts_contribution": self.bolts_contribution,
            "views_contribution": self.views_contribution,
            "table_contribution": self.table_contribution,
        }


@dataclass
class DensityReport:
    score: float = 0.0
    tier: str = "low"  # "low" / "medium" / "high"
    breakdown: DensityBreakdown = field(default_factory=DensityBreakdown)
    recommendations: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "tier": self.tier,
            "breakdown": self.breakdown.to_dict(),
            "recommendations": self.recommendations,
            "notes": self.notes,
        }


class DensityAnalyzer:
    """Computes the drawing density score and recommendations."""

    def analyze(
        self,
        analysis: AssemblyAnalysis,
        plan: DrawingPlan,
        dimensions_count: int,
        marks_final_count: int,
        sections_count: int = 0,
        details_count: int = 0,
    ) -> DensityReport:
        breakdown = DensityBreakdown()

        # Parts contribution (cap at 30)
        breakdown.parts_contribution = min(30.0, analysis.part_count * WEIGHT_PART)
        # Marks contribution (final marks after grouping, cap at 30)
        breakdown.marks_contribution = min(30.0, marks_final_count * WEIGHT_MARK)
        # Dimensions contribution (cap at 25)
        breakdown.dimensions_contribution = min(25.0, dimensions_count * WEIGHT_DIMENSION)
        # Bolts contribution (cap at 15)
        breakdown.bolts_contribution = min(15.0, analysis.bolt_count * WEIGHT_BOLT)
        # Views contribution (cap at 20)
        views_count = len(plan.views) + sections_count + details_count
        breakdown.views_contribution = min(20.0, views_count * WEIGHT_VIEW)
        # Table contribution (cap at 10)
        breakdown.table_contribution = 10.0 if plan.table.enabled else 0.0

        # Total score (cap at 100)
        score = (
            breakdown.parts_contribution
            + breakdown.marks_contribution
            + breakdown.dimensions_contribution
            + breakdown.bolts_contribution
            + breakdown.views_contribution
            + breakdown.table_contribution
        )
        score = min(100.0, score)

        # Determine tier
        if score <= TIER_LOW_MAX:
            tier = "low"
        elif score <= TIER_MEDIUM_MAX:
            tier = "medium"
        else:
            tier = "high"

        # Recommendations based on what's driving the score
        recommendations: List[str] = []
        if tier == "high":
            recommendations.append("Increase paper size (A4 → A3 → A2 → A1)")
            if breakdown.marks_contribution > 15:
                recommendations.append(
                    f"Reduce mark density (currently {marks_final_count} marks) - "
                    "enable grouping or hide less-important marks"
                )
            if breakdown.dimensions_contribution > 15:
                recommendations.append(
                    f"Reduce dimension count (currently {dimensions_count}) - "
                    "disable some categories (e.g. stiffener) or move to detail views"
                )
            if analysis.bolt_count > 20:
                recommendations.append("Add detail views to offload bolt-dense regions")
            if analysis.stiffener_count > 6:
                recommendations.append("Add section views to show stiffeners in cross-section")
        elif tier == "medium":
            if breakdown.marks_contribution > 20:
                recommendations.append("Consider enabling mark grouping")
            if breakdown.dimensions_contribution > 18:
                recommendations.append("Consider moving some dimensions to detail views")
            if analysis.stiffener_count > 4:
                recommendations.append("Section view recommended (would clarify stiffener layout)")

        log.info(
            f"Density score: {score:.1f}/100 ({tier}) - "
            f"parts={breakdown.parts_contribution:.0f} "
            f"marks={breakdown.marks_contribution:.0f} "
            f"dims={breakdown.dimensions_contribution:.0f} "
            f"bolts={breakdown.bolts_contribution:.0f} "
            f"views={breakdown.views_contribution:.0f} "
            f"table={breakdown.table_contribution:.0f}"
        )

        return DensityReport(
            score=score,
            tier=tier,
            breakdown=breakdown,
            recommendations=recommendations,
        )


__all__ = [
    "TIER_LOW_MAX",
    "TIER_MEDIUM_MAX",
    "TIER_HIGH_MAX",
    "WEIGHT_PART",
    "WEIGHT_MARK",
    "WEIGHT_DIMENSION",
    "WEIGHT_BOLT",
    "WEIGHT_VIEW",
    "WEIGHT_TABLE",
    "DensityBreakdown",
    "DensityReport",
    "DensityAnalyzer",
]
