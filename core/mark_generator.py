"""
Mark Generator.

Generates Part Marks for every part in the assembly using the
PartClassifier's mark format. The output is a list of PlannedPartMark
records carrying:
    - part_name
    - part_prefix
    - category
    - mark text (e.g. "WB/202")
    - number
    - group_key (used by Mark Grouping engine to detect similar parts)
    - paper-space anchor (x_mm, y_mm) — refined later by Mark Placement

The Mark Placement engine consumes this list and resolves collisions.
The Mark Grouping engine merges marks with identical group_key into a
single mark with a "TYP. N" / "(NX)" suffix.

Bolt Marks and Hole Dimensions are handled by separate engines.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.drawing_planner import MarkPlan
from core.logger import get_logger
from core.part_classifier import PartCategory, PartClassification

log = get_logger("core.mark_generator")


@dataclass
class PlannedPartMark:
    part_name: str
    part_prefix: str
    category: PartCategory
    mark: str
    number: int
    group_key: str       # used by Mark Grouping engine
    profile: str = ""
    material: str = ""
    length_mm: float = 0.0
    # Paper-space anchor (will be set by Mark Placement engine)
    x_mm: float = 0.0
    y_mm: float = 0.0
    # Whether this mark has been merged into a grouped mark
    grouped: bool = False
    group_count: int = 1  # 1 = standalone, N = grouped with N-1 others
    # The view this mark belongs to (refined by Placement)
    view_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "part_name": self.part_name,
            "part_prefix": self.part_prefix,
            "category": self.category.value,
            "mark": self.mark,
            "number": self.number,
            "group_key": self.group_key,
            "profile": self.profile,
            "material": self.material,
            "length_mm": self.length_mm,
            "x_mm": self.x_mm,
            "y_mm": self.y_mm,
            "grouped": self.grouped,
            "group_count": self.group_count,
            "view_name": self.view_name,
        }


@dataclass
class MarkGenerationReport:
    marks: List[PlannedPartMark] = field(default_factory=list)
    skipped_count: int = 0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "marks": [m.to_dict() for m in self.marks],
            "skipped_count": self.skipped_count,
            "notes": self.notes,
        }


class MarkGenerator:
    """Builds PlannedPartMark list from the assembly's classification results."""

    def generate(
        self,
        analysis: AssemblyAnalysis,
        mark_plan: MarkPlan,
    ) -> MarkGenerationReport:
        if not mark_plan.part_marks:
            return MarkGenerationReport(notes=["part_marks disabled in profile"])

        if analysis.part_classification is None:
            return MarkGenerationReport(notes=["no part classification available"])

        marks: List[PlannedPartMark] = []
        skipped = 0

        for cls in analysis.part_classification.classifications:
            # Find raw part info
            raw = self._find_raw(analysis, cls.name)
            if raw is None:
                skipped += 1
                continue

            # Build group key — used by Mark Grouping to detect identical parts
            # Two parts share a group key if they have:
            #   - same prefix (category)
            #   - same profile
            #   - same length
            #   - same material
            group_key = self._build_group_key(
                cls.prefix,
                str(raw.get("profile", "")),
                float(raw.get("length_mm", 0.0) or 0.0),
                str(raw.get("material", "")),
            )

            marks.append(PlannedPartMark(
                part_name=cls.name,
                part_prefix=cls.prefix,
                category=cls.category,
                mark=cls.mark,
                number=cls.number,
                group_key=group_key,
                profile=str(raw.get("profile", "")),
                material=str(raw.get("material", "")),
                length_mm=float(raw.get("length_mm", 0.0) or 0.0),
            ))

        log.info(f"Mark generator produced {len(marks)} marks (skipped {skipped})")
        return MarkGenerationReport(marks=marks, skipped_count=skipped)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _find_raw(analysis: AssemblyAnalysis, name: str) -> Optional[Dict[str, Any]]:
        if analysis.main_part and analysis.main_part.get("name") == name:
            return analysis.main_part
        for p in analysis.secondary_parts:
            if p.get("name") == name:
                return p
        return None

    @staticmethod
    def _build_group_key(prefix: str, profile: str, length_mm: float, material: str) -> str:
        """Build a key that uniquely identifies geometrically-identical parts."""
        # Round length to nearest 1mm to avoid float noise
        length_rounded = round(length_mm)
        return f"{prefix}|{profile}|{length_rounded}|{material}"


__all__ = [
    "PlannedPartMark",
    "MarkGenerationReport",
    "MarkGenerator",
]
