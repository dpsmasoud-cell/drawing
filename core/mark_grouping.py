"""
Smart Mark Grouping Engine.

Detects parts with identical geometry (same prefix + profile + length +
material) and merges their marks into a single mark with a "TYP. N" or
"(NX)" suffix — eliminating redundant marks on the drawing.

Rules:
    - If N identical parts exist where N >= group_threshold (default 3)
      → merge them into the first mark, append "TYP. N" (or "(NX)")
    - The first occurrence becomes the "representative" mark
    - The other N-1 parts are marked as `grouped=True` (placement engine
      will skip them)
    - If grouping is disabled in MarkPlan, do nothing
    - Unknown parts (category == UNKNOWN) are never grouped (keep their
      marks for QA visibility)

Output: MarkGroupingReport with:
    - the original marks list (mutated in-place)
    - representative marks (the ones that survive)
    - grouped-out marks (the ones that were merged away)
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from core.drawing_planner import MarkPlan
from core.logger import get_logger
from core.mark_generator import PlannedPartMark
from core.part_classifier import PartCategory

log = get_logger("core.mark_grouping")


# Format options for the group suffix
GROUP_FORMAT_TYP = "typ"      # "ST/101 TYP. 5"
GROUP_FORMAT_PAREN = "paren"  # "ST/101 (5X)"
GROUP_FORMAT_STAR = "star"    # "ST/101 ×5"
DEFAULT_GROUP_FORMAT = GROUP_FORMAT_TYP


@dataclass
class MarkGroup:
    representative: PlannedPartMark
    members: List[PlannedPartMark]
    count: int

    @property
    def suffix(self) -> str:
        return _format_suffix(self.count, DEFAULT_GROUP_FORMAT)

    def to_dict(self) -> dict:
        return {
            "representative_mark": self.representative.mark,
            "count": self.count,
            "members": [m.part_name for m in self.members],
            "suffix": self.suffix,
        }


@dataclass
class MarkGroupingReport:
    groups: List[MarkGroup] = field(default_factory=list)
    standalone_count: int = 0  # marks that were NOT grouped (unique parts)
    grouped_out_count: int = 0  # marks that were merged into a representative
    final_mark_count: int = 0   # standalone + 1 per group
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "groups": [g.to_dict() for g in self.groups],
            "standalone_count": self.standalone_count,
            "grouped_out_count": self.grouped_out_count,
            "final_mark_count": self.final_mark_count,
            "notes": self.notes,
        }


class MarkGroupingEngine:
    """Merges marks for identical parts into a single grouped mark."""

    def __init__(self, group_format: str = DEFAULT_GROUP_FORMAT) -> None:
        self.group_format = group_format

    def evaluate(
        self,
        marks: List[PlannedPartMark],
        mark_plan: MarkPlan,
    ) -> MarkGroupingReport:
        if not mark_plan.grouping:
            return MarkGroupingReport(
                standalone_count=len(marks),
                final_mark_count=len(marks),
                notes=["grouping disabled in profile"],
            )

        threshold = max(2, int(mark_plan.group_threshold))

        # Bucket marks by group_key
        buckets: Dict[str, List[PlannedPartMark]] = defaultdict(list)
        for m in marks:
            # Never group UNKNOWN parts — keep their marks for QA visibility
            if m.category == PartCategory.UNKNOWN:
                continue
            buckets[m.group_key].append(m)

        groups: List[MarkGroup] = []
        standalone = 0
        grouped_out = 0

        for key, members in buckets.items():
            if len(members) >= threshold:
                # Sort by part number for stable representative choice
                members_sorted = sorted(members, key=lambda m: m.number)
                rep = members_sorted[0]
                # Append suffix to the representative mark
                rep.grouped = False
                rep.group_count = len(members_sorted)
                # Mark other members as grouped-out
                for m in members_sorted[1:]:
                    m.grouped = True
                    m.group_count = len(members_sorted)
                groups.append(MarkGroup(
                    representative=rep,
                    members=members_sorted,
                    count=len(members_sorted),
                ))
                grouped_out += len(members_sorted) - 1
            else:
                # Below threshold — leave as standalone
                standalone += len(members)

        # Add UNKNOWN parts as standalone
        unknown_count = sum(1 for m in marks if m.category == PartCategory.UNKNOWN)
        standalone += unknown_count

        final_count = standalone + len(groups)
        log.info(
            f"Mark grouping: {len(groups)} groups formed, "
            f"{grouped_out} marks merged away, {standalone} standalone, "
            f"{final_count} final marks (from {len(marks)} original)"
        )

        return MarkGroupingReport(
            groups=groups,
            standalone_count=standalone,
            grouped_out_count=grouped_out,
            final_mark_count=final_count,
        )

    def format_grouped_mark(self, mark: str, count: int) -> str:
        """Append a group suffix to a mark string."""
        return f"{mark} {_format_suffix(count, self.group_format)}"


def _format_suffix(count: int, fmt: str) -> str:
    if count <= 1:
        return ""
    if fmt == GROUP_FORMAT_PAREN:
        return f"({count}X)"
    if fmt == GROUP_FORMAT_STAR:
        return f"×{count}"
    # default TYP
    return f"TYP. {count}"


__all__ = [
    "GROUP_FORMAT_TYP",
    "GROUP_FORMAT_PAREN",
    "GROUP_FORMAT_STAR",
    "DEFAULT_GROUP_FORMAT",
    "MarkGroup",
    "MarkGroupingReport",
    "MarkGroupingEngine",
]
