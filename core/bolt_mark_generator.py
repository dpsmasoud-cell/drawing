"""
Smart Bolt Mark Generator.

Generates bolt marks for each bolt group on the drawing.

Bolt mark format (configurable):
    - "{count}*D{diameter}"           -> "7*D18"
    - "{count}*D{diameter} {grade}"   -> "7*D18 8.8"
    - "{count}*D{diameter} {grade} {type}" -> "7*D18 8.8 BOLT assembly"

The default format is "{count}*D{diameter}" — matches the spec example.

The engine also performs smart grouping: bolt groups with the same
diameter + grade + bolt_type are merged into a single mark with a
combined count (e.g. 4*D18 + 6*D18 = 10*D18).

Output: BoltMarkReport with one PlannedBoltMark per unique (diameter, grade, type) tuple.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.assembly_analyzer import AssemblyAnalysis, BoltGroupSummary
from core.drawing_planner import MarkPlan
from core.logger import get_logger

log = get_logger("core.bolt_mark_generator")


# Format options
BOLT_FORMAT_COUNT_DIAMETER = "count_diameter"          # "7*D18"
BOLT_FORMAT_COUNT_DIAMETER_GRADE = "count_diameter_grade"  # "7*D18 8.8"
BOLT_FORMAT_FULL = "full"                              # "7*D18 8.8 BOLT assembly"
DEFAULT_BOLT_FORMAT = BOLT_FORMAT_COUNT_DIAMETER


@dataclass
class PlannedBoltMark:
    mark: str
    diameter_mm: float
    count: int
    grade: str = "—"
    bolt_type: str = "—"
    source_groups: List[str] = field(default_factory=list)  # original BoltGroupSummary.mark list
    # Paper-space anchor (refined by Mark Placement)
    x_mm: float = 0.0
    y_mm: float = 0.0
    view_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mark": self.mark,
            "diameter_mm": self.diameter_mm,
            "count": self.count,
            "grade": self.grade,
            "bolt_type": self.bolt_type,
            "source_groups": self.source_groups,
            "x_mm": self.x_mm,
            "y_mm": self.y_mm,
            "view_name": self.view_name,
        }


@dataclass
class BoltMarkReport:
    marks: List[PlannedBoltMark] = field(default_factory=list)
    grouped_count: int = 0  # how many original bolt groups were merged
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "marks": [m.to_dict() for m in self.marks],
            "grouped_count": self.grouped_count,
            "notes": self.notes,
        }


class BoltMarkGenerator:
    """Builds PlannedBoltMark list from the assembly's bolt groups."""

    def __init__(self, format_style: str = DEFAULT_BOLT_FORMAT) -> None:
        self.format_style = format_style

    def generate(
        self,
        analysis: AssemblyAnalysis,
        mark_plan: MarkPlan,
    ) -> BoltMarkReport:
        if not mark_plan.bolt_marks:
            return BoltMarkReport(notes=["bolt_marks disabled in profile"])

        if not analysis.bolt_groups:
            return BoltMarkReport(notes=["no bolt groups in assembly"])

        # Group bolt groups by (diameter, grade, bolt_type)
        buckets: Dict[Tuple[float, str, str], List[BoltGroupSummary]] = defaultdict(list)
        for bg in analysis.bolt_groups:
            key = (bg.diameter_mm, bg.grade, bg.bolt_type)
            buckets[key].append(bg)

        marks: List[PlannedBoltMark] = []
        grouped = 0

        for (diameter, grade, btype), groups in buckets.items():
            total_count = sum(g.count for g in groups)
            source_marks = [g.mark for g in groups]

            # If more than one group was merged, count it
            if len(groups) > 1:
                grouped += len(groups) - 1

            mark_text = self._format_mark(total_count, diameter, grade, btype)
            marks.append(PlannedBoltMark(
                mark=mark_text,
                diameter_mm=diameter,
                count=total_count,
                grade=grade,
                bolt_type=btype,
                source_groups=source_marks,
            ))

        # Sort by diameter then count for stable output
        marks.sort(key=lambda m: (m.diameter_mm, -m.count))

        log.info(
            f"Bolt mark generator: {len(marks)} unique marks "
            f"from {len(analysis.bolt_groups)} original groups "
            f"({grouped} merged)"
        )
        return BoltMarkReport(marks=marks, grouped_count=grouped)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _format_mark(self, count: int, diameter: float, grade: str, btype: str) -> str:
        # Diameter as int if whole number, else float
        d_str = f"{int(diameter)}" if diameter == int(diameter) else f"{diameter:g}"
        if self.format_style == BOLT_FORMAT_COUNT_DIAMETER_GRADE:
            return f"{count}*D{d_str} {grade}"
        if self.format_style == BOLT_FORMAT_FULL:
            return f"{count}*D{d_str} {grade} {btype}"
        # default
        return f"{count}*D{d_str}"


__all__ = [
    "BOLT_FORMAT_COUNT_DIAMETER",
    "BOLT_FORMAT_COUNT_DIAMETER_GRADE",
    "BOLT_FORMAT_FULL",
    "DEFAULT_BOLT_FORMAT",
    "PlannedBoltMark",
    "BoltMarkReport",
    "BoltMarkGenerator",
]
