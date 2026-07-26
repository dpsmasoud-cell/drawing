"""
Smart Section View Planner.

Decides whether to add Section Views to the drawing and where to cut.

Rules (from profile.section_view_rules):
    - enabled: False -> no section views
    - min_stiffeners_for_section: 4 -> at least 4 stiffeners needed
    - preferred_position: "mid_span" / "haunch" / "supports" / "field_splice"

Algorithm:
    1. If section_view_rules.enabled is False, return empty plan.
    2. If analysis.stiffener_count < min_stiffeners_for_section, return empty plan.
    3. Otherwise, propose 1-2 section views at:
       - preferred_position (if specified)
       - +1 secondary section at the densest part of the assembly
       (e.g. near a support where bolts/stiffeners cluster)
    4. Sections are labeled A-A, B-B, ... in order of proposal.

Output: SectionViewPlan consumed by Drawing Builder.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.drawing_planner import DrawingPlan
from core.logger import get_logger
from core.rule_engine import SectionViewRule

log = get_logger("core.section_view_planner")


# Position multipliers — where along the assembly length to cut (0.0 to 1.0)
POSITION_MULTIPLIERS = {
    "mid_span": 0.5,
    "haunch": 0.15,        # near the support (rafter haunch)
    "supports": 0.05,      # very close to support
    "field_splice": 0.33,  # 1/3 of the span
    "mid_height": 0.5,
    "base": 0.0,
    "top": 1.0,
}


@dataclass
class PlannedSectionView:
    label: str             # "A-A"
    cut_position_mm: float  # distance from start of assembly
    cut_position_normalized: float  # 0.0 - 1.0
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "cut_position_mm": self.cut_position_mm,
            "cut_position_normalized": self.cut_position_normalized,
            "reason": self.reason,
        }


@dataclass
class SectionViewPlan:
    sections: List[PlannedSectionView] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "sections": [s.to_dict() for s in self.sections],
            "skipped": self.skipped,
            "skip_reason": self.skip_reason,
        }


class SectionViewPlanner:
    """Decides where to add section views on the drawing."""

    def plan(
        self,
        analysis: AssemblyAnalysis,
        section_rules: SectionViewRule,
        overall_length_mm: Optional[float] = None,
    ) -> SectionViewPlan:
        if not section_rules.enabled:
            return SectionViewPlan(skipped=True, skip_reason="section views disabled in profile")

        # Need at least the minimum stiffener count
        if analysis.stiffener_count < section_rules.min_stiffeners_for_section:
            return SectionViewPlan(
                skipped=True,
                skip_reason=(
                    f"stiffener count {analysis.stiffener_count} < "
                    f"minimum {section_rules.min_stiffeners_for_section}"
                ),
            )

        # Need a length to position the cut
        if overall_length_mm is not None:
            length = overall_length_mm
        else:
            length = analysis.overall_length_mm
        if length <= 0:
            return SectionViewPlan(
                skipped=True,
                skip_reason="no overall length available",
            )

        sections: List[PlannedSectionView] = []
        labels = ["A-A", "B-B", "C-C", "D-D", "E-E"]

        # Primary section at preferred position
        pref_pos = section_rules.preferred_position or "mid_span"
        primary_norm = POSITION_MULTIPLIERS.get(pref_pos, 0.5)
        primary_mm = length * primary_norm
        sections.append(PlannedSectionView(
            label=labels[0],
            cut_position_mm=primary_mm,
            cut_position_normalized=primary_norm,
            reason=f"primary cut at {pref_pos} ({primary_norm*100:.0f}% of length)",
        ))

        # Secondary section at the densest region (e.g. near a support)
        # Heuristic: if there are bolt groups, place a secondary section at
        # 1/6 of the length (close to a support)
        secondary_norm = 1.0 / 6.0  # default; overridden if not added
        if analysis.bolt_groups and len(labels) > 1:
            secondary_norm = 1.0 / 6.0
            secondary_mm = length * secondary_norm
            # Don't add if too close to primary
            if abs(secondary_norm - primary_norm) > 0.15:
                sections.append(PlannedSectionView(
                    label=labels[1],
                    cut_position_mm=secondary_mm,
                    cut_position_normalized=secondary_norm,
                    reason="secondary cut near support (high bolt density region)",
                ))
            else:
                # Primary too close to 1/6 — try 5/6 instead
                secondary_norm = 5.0 / 6.0
                secondary_mm = length * secondary_norm
                if abs(secondary_norm - primary_norm) > 0.15:
                    sections.append(PlannedSectionView(
                        label=labels[1],
                        cut_position_mm=secondary_mm,
                        cut_position_normalized=secondary_norm,
                        reason="secondary cut near far support (high bolt density region)",
                    ))

        # Tertiary section at 5/6 if assembly is very long
        if length > 6000.0 and len(labels) > 2:
            tertiary_norm = 5.0 / 6.0
            tertiary_mm = length * tertiary_norm
            if abs(tertiary_norm - primary_norm) > 0.15 and abs(tertiary_norm - secondary_norm) > 0.15:
                sections.append(PlannedSectionView(
                    label=labels[2],
                    cut_position_mm=tertiary_mm,
                    cut_position_normalized=tertiary_norm,
                    reason="tertiary cut at far support (long assembly)",
                ))

        log.info(
            f"Section view plan: {len(sections)} sections proposed "
            f"(stiffeners={analysis.stiffener_count}, length={length:.0f}mm)"
        )
        return SectionViewPlan(sections=sections)


__all__ = [
    "POSITION_MULTIPLIERS",
    "PlannedSectionView",
    "SectionViewPlan",
    "SectionViewPlanner",
]
