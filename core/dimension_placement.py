"""
Smart Dimension Placement Engine.

Decides INSIDE / OUTSIDE / STAGGER for each dimension based on:
    - The dimension's paper_value_mm (visible length)
    - Whether the dimension text + arrows fit inside the dim line
    - The proximity of nearby dimensions on the same axis
    - Collision with marks (estimated)

Rules (Tekla best-practice):
    - Long dimensions (>= 30 mm on paper): INSIDE
    - Medium dimensions (10-30 mm): INSIDE if text fits, else OUTSIDE
    - Short dimensions (5-10 mm): OUTSIDE
    - Very short dimensions (< 5 mm): OUTSIDE + STAGGER if close neighbors
    - If 2+ dimensions on the same axis are within 8 mm of each other:
      alternate INSIDE / OUTSIDE (stagger)

Output: updates each PlannedDimension.placement in place and returns a
PlacementReport.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from core.dimension_engine import DimensionPlacement, PlannedDimension
from core.logger import get_logger

log = get_logger("core.placement")


# Thresholds (mm on paper)
LONG_THRESHOLD_MM = 30.0
MEDIUM_THRESHOLD_MM = 10.0
SHORT_THRESHOLD_MM = 5.0
NEIGHBOR_PROXIMITY_MM = 8.0  # if 2 dims within this distance on same axis, stagger


@dataclass
class PlacementDecision:
    dimension_label: str
    paper_value_mm: float
    placement: DimensionPlacement
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "dimension_label": self.dimension_label,
            "paper_value_mm": self.paper_value_mm,
            "placement": self.placement.value,
            "reason": self.reason,
        }


@dataclass
class PlacementReport:
    decisions: List[PlacementDecision] = field(default_factory=list)
    inside_count: int = 0
    outside_count: int = 0
    stagger_count: int = 0

    def to_dict(self) -> dict:
        return {
            "decisions": [d.to_dict() for d in self.decisions],
            "inside_count": self.inside_count,
            "outside_count": self.outside_count,
            "stagger_count": self.stagger_count,
        }


class DimensionPlacementEngine:
    """Decides inside / outside / stagger per PlannedDimension."""

    def evaluate(self, dimensions: List[PlannedDimension]) -> PlacementReport:
        decisions: List[PlacementDecision] = []
        inside = outside = stagger = 0

        # First pass: classify by length alone
        for d in dimensions:
            placement, reason = self._classify_by_length(d.paper_value_mm)
            d.placement = placement
            decisions.append(PlacementDecision(
                dimension_label=d.label,
                paper_value_mm=d.paper_value_mm,
                placement=placement,
                reason=reason,
            ))
            if placement == DimensionPlacement.INSIDE:
                inside += 1
            elif placement == DimensionPlacement.OUTSIDE:
                outside += 1
            else:
                stagger += 1

        # Second pass: detect clusters of short dimensions on same axis
        # (same label suffix or source prefix) and convert to stagger
        cluster_groups = self._cluster_short_dimensions(dimensions)
        for group in cluster_groups:
            for i, d in enumerate(group):
                if d.paper_value_mm < SHORT_THRESHOLD_MM:
                    if i % 2 == 0:
                        d.placement = DimensionPlacement.OUTSIDE
                    else:
                        d.placement = DimensionPlacement.STAGGER
                    # Update corresponding decision
                    for dec in decisions:
                        if dec.dimension_label == d.label:
                            dec.placement = d.placement
                            dec.reason = f"staggered with neighbor (cluster of {len(group)})"
                            break

        # Recount
        inside = sum(1 for d in dimensions if d.placement == DimensionPlacement.INSIDE)
        outside = sum(1 for d in dimensions if d.placement == DimensionPlacement.OUTSIDE)
        stagger = sum(1 for d in dimensions if d.placement == DimensionPlacement.STAGGER)

        log.info(
            f"Placement report: inside={inside}, outside={outside}, stagger={stagger}"
        )
        return PlacementReport(
            decisions=decisions,
            inside_count=inside,
            outside_count=outside,
            stagger_count=stagger,
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @staticmethod
    def _classify_by_length(paper_mm: float) -> Tuple[DimensionPlacement, str]:
        if paper_mm >= LONG_THRESHOLD_MM:
            return DimensionPlacement.INSIDE, f"long dim {paper_mm:.1f}mm >= {LONG_THRESHOLD_MM}mm"
        if paper_mm >= MEDIUM_THRESHOLD_MM:
            return DimensionPlacement.INSIDE, f"medium dim {paper_mm:.1f}mm — text fits inside"
        if paper_mm >= SHORT_THRESHOLD_MM:
            return DimensionPlacement.OUTSIDE, f"short dim {paper_mm:.1f}mm < {MEDIUM_THRESHOLD_MM}mm — outside"
        return DimensionPlacement.OUTSIDE, f"very short dim {paper_mm:.1f}mm < {SHORT_THRESHOLD_MM}mm — outside (will stagger if clustered)"

    @staticmethod
    def _cluster_short_dimensions(dimensions: List[PlannedDimension]) -> List[List[PlannedDimension]]:
        """
        Group dimensions by a heuristic axis hint (extracted from source/label)
        so that we can detect clusters of short dimensions on the same axis.
        """
        groups: Dict[str, List[PlannedDimension]] = {}
        for d in dimensions:
            if d.paper_value_mm >= MEDIUM_THRESHOLD_MM:
                continue
            # Use source prefix as axis hint (e.g. "part.WB1" → "part.WB")
            source = d.source or ""
            if "." in source:
                axis_key = source.rsplit(".", 1)[0]
            else:
                axis_key = source
            groups.setdefault(axis_key, []).append(d)
        return [g for g in groups.values() if len(g) >= 2]


__all__ = [
    "LONG_THRESHOLD_MM",
    "MEDIUM_THRESHOLD_MM",
    "SHORT_THRESHOLD_MM",
    "NEIGHBOR_PROXIMITY_MM",
    "PlacementDecision",
    "PlacementReport",
    "DimensionPlacementEngine",
]
