"""
Automatic Dimension Exaggeration Engine.

Decides whether each PlannedDimension should be exaggerated based on its
paper-visible length and the rule thresholds.

Thresholds (from default_rules.json -> dimension_rules.exaggeration_levels):
    < 3 mm  → STRONG exaggeration
    3-6 mm  → MEDIUM exaggeration
    6-10 mm → NORMAL exaggeration (slight)
    > 10 mm → NONE

The decision can also be scaled by:
    - Paper Scaling: thresholds compared against paper_value_mm
    - Model Scaling: thresholds compared against model_value_mm scaled
                     by an additional user factor

Uses Tekla's native dimension exaggeration feature when running live:
the Decision is computed in our engine; the application to Tekla happens
in DrawingBuilder.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.dimension_engine import ExaggerationLevel, PlannedDimension
from core.drawing_planner import DimensionPlan
from core.logger import get_logger

log = get_logger("core.exaggeration")


# Default thresholds (mm on paper) — overridden by RuleSet if present
DEFAULT_THRESHOLDS = {
    "strong": 3.0,
    "medium": 6.0,
    "normal": 10.0,
}

DEFAULT_THRESHOLD_MM = 5.0  # global "below this, exaggeration kicks in"


@dataclass
class ExaggerationDecision:
    dimension_label: str
    paper_value_mm: float
    level: ExaggerationLevel
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "dimension_label": self.dimension_label,
            "paper_value_mm": self.paper_value_mm,
            "level": self.level.value,
            "reason": self.reason,
        }


@dataclass
class ExaggerationReport:
    decisions: List[ExaggerationDecision] = field(default_factory=list)
    exaggerated_count: int = 0
    strong_count: int = 0
    medium_count: int = 0
    normal_count: int = 0
    none_count: int = 0
    scaling_mode: str = "paper"  # 'paper' or 'model'

    def to_dict(self) -> dict:
        return {
            "decisions": [d.to_dict() for d in self.decisions],
            "exaggerated_count": self.exaggerated_count,
            "strong_count": self.strong_count,
            "medium_count": self.medium_count,
            "normal_count": self.normal_count,
            "none_count": self.none_count,
            "scaling_mode": self.scaling_mode,
        }


class ExaggerationEngine:
    """Decides exaggeration level per PlannedDimension."""

    def __init__(
        self,
        thresholds: Optional[Dict[str, float]] = None,
        global_threshold_mm: float = DEFAULT_THRESHOLD_MM,
        scaling_mode: str = "paper",
    ) -> None:
        self.thresholds = thresholds or dict(DEFAULT_THRESHOLDS)
        self.global_threshold_mm = global_threshold_mm
        self.scaling_mode = scaling_mode

    @classmethod
    def from_plan(cls, dim_plan: DimensionPlan, scaling_mode: str = "paper") -> "ExaggerationEngine":
        return cls(
            thresholds=dict(dim_plan.exaggeration_levels) if dim_plan.exaggeration_levels else None,
            global_threshold_mm=dim_plan.exaggeration_threshold_mm,
            scaling_mode=scaling_mode,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def evaluate(self, dimensions: List[PlannedDimension]) -> ExaggerationReport:
        decisions: List[ExaggerationDecision] = []
        strong = medium = normal = none = 0

        for d in dimensions:
            # Determine the comparison value based on scaling_mode
            compare_value = d.paper_value_mm if self.scaling_mode == "paper" else d.model_value_mm

            level, reason = self._decide(compare_value, d.label)
            decisions.append(ExaggerationDecision(
                dimension_label=d.label,
                paper_value_mm=d.paper_value_mm,
                level=level,
                reason=reason,
            ))
            # Update the PlannedDimension in place
            d.exaggeration = level

            if level == ExaggerationLevel.STRONG:
                strong += 1
            elif level == ExaggerationLevel.MEDIUM:
                medium += 1
            elif level == ExaggerationLevel.NORMAL:
                normal += 1
            else:
                none += 1

        exaggerated = strong + medium + normal
        log.info(
            f"Exaggeration report: {exaggerated}/{len(dimensions)} exaggerated "
            f"(strong={strong}, medium={medium}, normal={normal}, none={none})"
        )
        return ExaggerationReport(
            decisions=decisions,
            exaggerated_count=exaggerated,
            strong_count=strong,
            medium_count=medium,
            normal_count=normal,
            none_count=none,
            scaling_mode=self.scaling_mode,
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _decide(self, value_mm: float, label: str) -> tuple[ExaggerationLevel, str]:
        strong_t = self.thresholds.get("strong", DEFAULT_THRESHOLDS["strong"])
        medium_t = self.thresholds.get("medium", DEFAULT_THRESHOLDS["medium"])
        normal_t = self.thresholds.get("normal", DEFAULT_THRESHOLDS["normal"])

        # If below the global threshold, exaggeration always kicks in
        if value_mm < self.global_threshold_mm:
            if value_mm < strong_t:
                return ExaggerationLevel.STRONG, f"{value_mm:.2f}mm < strong threshold {strong_t}mm"
            if value_mm < medium_t:
                return ExaggerationLevel.MEDIUM, f"{value_mm:.2f}mm < medium threshold {medium_t}mm"
            if value_mm < normal_t:
                return ExaggerationLevel.NORMAL, f"{value_mm:.2f}mm < normal threshold {normal_t}mm"

        # Above global threshold - still apply tier rules if very small
        if value_mm < strong_t:
            return ExaggerationLevel.STRONG, f"{value_mm:.2f}mm < strong threshold {strong_t}mm"
        if value_mm < medium_t:
            return ExaggerationLevel.MEDIUM, f"{value_mm:.2f}mm < medium threshold {medium_t}mm"
        if value_mm < normal_t:
            return ExaggerationLevel.NORMAL, f"{value_mm:.2f}mm < normal threshold {normal_t}mm"
        return ExaggerationLevel.NONE, f"{value_mm:.2f}mm >= normal threshold {normal_t}mm"


__all__ = [
    "DEFAULT_THRESHOLDS",
    "DEFAULT_THRESHOLD_MM",
    "ExaggerationDecision",
    "ExaggerationReport",
    "ExaggerationEngine",
]
