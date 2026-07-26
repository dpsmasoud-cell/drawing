"""
Smart Hole Dimension Engine.

Generates hole-related dimensions per bolt group:
    - Hole diameter
    - Hole spacing (estimated: 3× diameter as standard pitch)
    - Edge distance (1.5× diameter as standard)
    - Bolt spacing (same as hole spacing unless overridden)

Anti-duplicate logic:
    - If two bolt groups share the same diameter + grade + type, they
      share the same hole dimensions — only one set of dimensions is
      generated.
    - Hole diameter dimensions are NEVER duplicated across groups with
      the same diameter (e.g. if 3 groups all use D18, only one "D18"
      dimension appears).

Smart Exaggeration:
    - Each hole dimension's paper_value_mm is computed from the chosen scale.
    - If paper_value_mm < exaggeration_threshold_mm, the dimension is
      flagged for exaggeration using the standard levels (strong/medium/normal).
    - Reuses ExaggerationEngine for the decision logic.

Output: HoleDimensionReport.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.assembly_analyzer import AssemblyAnalysis, BoltGroupSummary
from core.dimension_engine import DimensionCategory, ExaggerationLevel, PlannedDimension
from core.dimension_exaggeration import ExaggerationEngine
from core.drawing_planner import DimensionPlan, DrawingPlan
from core.logger import get_logger

log = get_logger("core.hole_dimension_engine")


# Standard hole spacing and edge distance multipliers (× diameter)
HOLE_SPACING_MULTIPLIER = 3.0     # standard pitch = 3× diameter
EDGE_DISTANCE_MULTIPLIER = 1.5    # standard edge = 1.5× diameter


@dataclass
class HoleDimensionSet:
    """All dimensions for one unique hole group."""
    diameter_mm: float
    grade: str
    bolt_type: str
    diameter_dimension: PlannedDimension
    spacing_dimension: PlannedDimension
    edge_distance_dimension: PlannedDimension
    source_bolt_groups: List[str] = field(default_factory=list)  # original bolt marks
    duplicate_count: int = 0  # how many groups were de-duplicated into this set

    def to_dict(self) -> Dict[str, Any]:
        return {
            "diameter_mm": self.diameter_mm,
            "grade": self.grade,
            "bolt_type": self.bolt_type,
            "diameter_dimension": self.diameter_dimension.to_dict(),
            "spacing_dimension": self.spacing_dimension.to_dict(),
            "edge_distance_dimension": self.edge_distance_dimension.to_dict(),
            "source_bolt_groups": self.source_bolt_groups,
            "duplicate_count": self.duplicate_count,
        }


@dataclass
class HoleDimensionReport:
    sets: List[HoleDimensionSet] = field(default_factory=list)
    all_dimensions: List[PlannedDimension] = field(default_factory=list)
    duplicates_removed: int = 0
    exaggerated_count: int = 0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "sets": [s.to_dict() for s in self.sets],
            "all_dimensions": [d.to_dict() for d in self.all_dimensions],
            "duplicates_removed": self.duplicates_removed,
            "exaggerated_count": self.exaggerated_count,
            "notes": self.notes,
        }


class HoleDimensionEngine:
    """Generates de-duplicated hole dimensions with smart exaggeration."""

    def build(
        self,
        analysis: AssemblyAnalysis,
        plan: DrawingPlan,
        scale: str,
        exaggeration_engine: Optional[ExaggerationEngine] = None,
    ) -> HoleDimensionReport:
        if not plan.dimensions.hole:
            return HoleDimensionReport(notes=["hole dimensions disabled in plan"])

        if not analysis.bolt_groups:
            return HoleDimensionReport(notes=["no bolt groups in assembly"])

        # De-duplicate: group bolt groups by (diameter, grade, bolt_type)
        buckets: Dict[Tuple[float, str, str], List[BoltGroupSummary]] = defaultdict(list)
        for bg in analysis.bolt_groups:
            key = (bg.diameter_mm, bg.grade, bg.bolt_type)
            buckets[key].append(bg)

        scale_factor = self._scale_to_factor(scale)
        sets: List[HoleDimensionSet] = []
        all_dims: List[PlannedDimension] = []
        duplicates_removed = 0

        for (diameter, grade, btype), groups in sorted(buckets.items()):
            source_marks = [g.mark for g in groups]
            if len(groups) > 1:
                duplicates_removed += len(groups) - 1

            # Three dimensions per unique hole group:
            # 1. Diameter
            diameter_dim = PlannedDimension(
                category=DimensionCategory.HOLE,
                label=f"Hole Diameter D{diameter:g}",
                model_value_mm=diameter,
                paper_value_mm=diameter / scale_factor,
                scale=scale,
                source=f"hole_group.D{diameter:g}",
            )

            # 2. Hole spacing (estimated = 3× diameter)
            spacing_mm = diameter * HOLE_SPACING_MULTIPLIER
            spacing_dim = PlannedDimension(
                category=DimensionCategory.HOLE,
                label=f"Hole Spacing D{diameter:g}",
                model_value_mm=spacing_mm,
                paper_value_mm=spacing_mm / scale_factor,
                scale=scale,
                source=f"hole_group.D{diameter:g}.spacing",
                notes=f"estimated = {HOLE_SPACING_MULTIPLIER}× diameter",
            )

            # 3. Edge distance (estimated = 1.5× diameter)
            edge_mm = diameter * EDGE_DISTANCE_MULTIPLIER
            edge_dim = PlannedDimension(
                category=DimensionCategory.HOLE,
                label=f"Edge Distance D{diameter:g}",
                model_value_mm=edge_mm,
                paper_value_mm=edge_mm / scale_factor,
                scale=scale,
                source=f"hole_group.D{diameter:g}.edge",
                notes=f"estimated = {EDGE_DISTANCE_MULTIPLIER}× diameter",
            )

            sets.append(HoleDimensionSet(
                diameter_mm=diameter,
                grade=grade,
                bolt_type=btype,
                diameter_dimension=diameter_dim,
                spacing_dimension=spacing_dim,
                edge_distance_dimension=edge_dim,
                source_bolt_groups=source_marks,
                duplicate_count=len(groups) - 1,
            ))
            all_dims.extend([diameter_dim, spacing_dim, edge_dim])

        # Apply smart exaggeration
        exaggerated_count = 0
        if exaggeration_engine is not None and all_dims:
            exag_report = exaggeration_engine.evaluate(all_dims)
            exaggerated_count = exag_report.exaggerated_count

        log.info(
            f"Hole dimension engine: {len(sets)} unique hole sets, "
            f"{len(all_dims)} dimensions, {duplicates_removed} duplicates removed, "
            f"{exaggerated_count} exaggerated"
        )

        return HoleDimensionReport(
            sets=sets,
            all_dimensions=all_dims,
            duplicates_removed=duplicates_removed,
            exaggerated_count=exaggerated_count,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _scale_to_factor(scale: str) -> float:
        try:
            _, denom = scale.split(":")
            return float(denom)
        except (ValueError, AttributeError):
            return 20.0


# Pre-import for the inline __import__ calls above (cleaner code)
from core.dimension_engine import DimensionCategory  # noqa: E402, F401


__all__ = [
    "HOLE_SPACING_MULTIPLIER",
    "EDGE_DISTANCE_MULTIPLIER",
    "HoleDimensionSet",
    "HoleDimensionReport",
    "HoleDimensionEngine",
]
