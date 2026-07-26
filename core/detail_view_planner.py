"""
Smart Detail View Planner.

Decides whether to add Detail Views to the drawing and which regions to
enlarge.

Rules (from profile.detail_view_rules):
    - enabled: False -> no detail views
    - bolt_density_threshold: 6 -> if a region has >= 6 bolts, add detail
    - preferred_regions: ["supports", "field_splice", ...] -> always add
      a detail at these regions

Algorithm:
    1. If detail_view_rules.enabled is False, return empty plan.
    2. Walk bolt groups; estimate density (bolts per meter) along the assembly.
    3. Find regions where bolt density >= threshold -> propose detail view.
    4. Also propose details at preferred_regions (mapped to length fractions).
    5. Cap at 4 detail views per drawing.
    6. Details are labeled "Detail A", "Detail B", ... in order of proposal.

Output: DetailViewPlan consumed by Drawing Builder.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.logger import get_logger
from core.rule_engine import DetailViewRule

log = get_logger("core.detail_view_planner")


# Preferred region -> length fraction (along main axis)
REGION_FRACTIONS = {
    "supports": [0.05, 0.95],
    "base": [0.0],
    "top": [1.0],
    "mid_span": [0.5],
    "haunch": [0.15, 0.85],
    "ridge": [0.5],
    "field_splice": [0.33, 0.67],
    "cap_plate": [1.0],
}

MAX_DETAILS_PER_DRAWING = 4


@dataclass
class PlannedDetailView:
    label: str  # "Detail A"
    center_position_mm: float
    center_position_normalized: float  # 0.0 - 1.0
    region_name: str = ""
    bolt_count_in_region: int = 0
    zoom_factor: float = 2.0  # how much to zoom compared to main view
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "center_position_mm": self.center_position_mm,
            "center_position_normalized": self.center_position_normalized,
            "region_name": self.region_name,
            "bolt_count_in_region": self.bolt_count_in_region,
            "zoom_factor": self.zoom_factor,
            "reason": self.reason,
        }


@dataclass
class DetailViewPlan:
    details: List[PlannedDetailView] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "details": [d.to_dict() for d in self.details],
            "skipped": self.skipped,
            "skip_reason": self.skip_reason,
        }


class DetailViewPlanner:
    """Decides where to add detail views on the drawing."""

    def plan(
        self,
        analysis: AssemblyAnalysis,
        detail_rules: DetailViewRule,
        overall_length_mm: Optional[float] = None,
    ) -> DetailViewPlan:
        if not detail_rules.enabled:
            return DetailViewPlan(skipped=True, skip_reason="detail views disabled in profile")

        # Use explicit override if provided, else fall back to analysis
        if overall_length_mm is not None:
            length = overall_length_mm
        else:
            length = analysis.overall_length_mm
        if length <= 0:
            return DetailViewPlan(skipped=True, skip_reason="no overall length available")

        details: List[PlannedDetailView] = []
        labels = ["Detail A", "Detail B", "Detail C", "Detail D"]

        # Threshold for bolt density (bolts per meter of assembly length)
        # Convert the integer threshold (e.g. 6) to bolts-per-meter using
        # the assembly length as a reference.
        length_m = max(length / 1000.0, 0.5)  # at least 0.5m
        # Per-region bolt count threshold (absolute)
        region_bolt_threshold = detail_rules.bolt_density_threshold

        # Walk bolt groups and find dense regions
        # We split the assembly into N bins and count bolts in each bin
        n_bins = max(4, min(10, int(length_m * 2)))  # 2 bins per meter, capped 4-10
        bin_size = length / n_bins
        bin_bolt_counts: List[int] = [0] * n_bins

        # Distribute bolt counts across bins (heuristic: assume each bolt group
        # occupies a region near its position. Without real positions, we spread
        # evenly across the assembly, weighted by group size)
        total_bolts = sum(bg.count for bg in analysis.bolt_groups)
        if total_bolts > 0 and analysis.bolt_groups:
            # Spread each bolt group's count across the bins proportionally
            # to a normal distribution centered on its assumed position.
            # For simplicity, we assume bolt groups are spread evenly.
            per_group_share = total_bolts / len(analysis.bolt_groups)
            for i, bg in enumerate(analysis.bolt_groups):
                # Distribute group across bins - simple even split for now
                center_bin = (i + 0.5) * n_bins / len(analysis.bolt_groups)
                # Spread to nearest 2 bins
                center_idx = int(center_bin) % n_bins
                bin_bolt_counts[center_idx] += int(per_group_share * 0.6)
                if center_idx + 1 < n_bins:
                    bin_bolt_counts[center_idx + 1] += int(per_group_share * 0.4)

        # Find dense bins
        dense_bins = [
            (i, count) for i, count in enumerate(bin_bolt_counts)
            if count >= region_bolt_threshold
        ]

        # Add detail views for dense regions
        for bin_idx, count in dense_bins:
            if len(details) >= MAX_DETAILS_PER_DRAWING:
                break
            center_norm = (bin_idx + 0.5) / n_bins
            center_mm = length * center_norm
            details.append(PlannedDetailView(
                label=labels[len(details) % len(labels)],
                center_position_mm=center_mm,
                center_position_normalized=center_norm,
                region_name="dense_bolt_region",
                bolt_count_in_region=count,
                zoom_factor=2.0,
                reason=f"bolt density {count} >= threshold {region_bolt_threshold}",
            ))

        # Add detail views for preferred regions
        for region in detail_rules.preferred_regions:
            if len(details) >= MAX_DETAILS_PER_DRAWING:
                break
            fractions = REGION_FRACTIONS.get(region, [0.5])
            for frac in fractions:
                if len(details) >= MAX_DETAILS_PER_DRAWING:
                    break
                # Skip if too close to an existing detail
                too_close = any(
                    abs(d.center_position_normalized - frac) < 0.1
                    for d in details
                )
                if too_close:
                    continue
                center_mm = length * frac
                details.append(PlannedDetailView(
                    label=labels[len(details) % len(labels)],
                    center_position_mm=center_mm,
                    center_position_normalized=frac,
                    region_name=region,
                    bolt_count_in_region=0,
                    zoom_factor=2.0,
                    reason=f"preferred region '{region}'",
                ))

        # Sort by position for stable display
        details.sort(key=lambda d: d.center_position_normalized)
        # Reassign labels A, B, C, ... in sorted order
        for i, d in enumerate(details):
            d.label = f"Detail {chr(ord('A') + i)}"

        log.info(
            f"Detail view plan: {len(details)} details proposed "
            f"(dense_bins={len(dense_bins)}, preferred_regions={len(detail_rules.preferred_regions)})"
        )
        return DetailViewPlan(details=details)


__all__ = [
    "REGION_FRACTIONS",
    "MAX_DETAILS_PER_DRAWING",
    "PlannedDetailView",
    "DetailViewPlan",
    "DetailViewPlanner",
]
