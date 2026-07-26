"""
Smart Plate Side Mark Engine.

Decides whether to apply a Plate Side Mark to each plate-shaped part
(WB, FP, BP, FG, GP, CPL) on the drawing.

Inputs:
    - PlannedDimension list (so we know which plates have small dimensions)
    - MarkPlan (which prefixes the profile wants marked)
    - Per-part info (width, thickness)

Decision rules:
    1. Only consider parts whose prefix is in mark_plan.plate_side_mark_prefixes
    2. Always mark plates with thickness < 12 mm (too thin for inline text)
    3. Always mark plates with width:thickness ratio > 20 (slender)
    4. Always mark if a related PLATE dimension was exaggerated (Strong/Medium)
    5. Skip if the part is a stiffener (handled by Part Mark, not Plate Side Mark)
    6. Default symbol = "F" (flange) for FP/FG, "W" (web) for WB, "B" (base) for BP

Output: list of PlannedPlateSideMark + a report.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.dimension_engine import ExaggerationLevel, PlannedDimension
from core.drawing_planner import MarkPlan
from core.logger import get_logger
from core.part_classifier import PartCategory

log = get_logger("core.plate_side_mark")


# Thresholds
THIN_PLATE_MM = 12.0         # plates thinner than this always get marked
SLENDER_RATIO = 20.0         # width:thickness ratio above this always gets marked
DEFAULT_SYMBOL_SIZE_MM = 5.0
DEFAULT_OFFSET_MM = 3.0


# Symbol per category (Tekla convention)
CATEGORY_SYMBOL = {
    PartCategory.WEB_PLATE: "W",
    PartCategory.FP_PLATE: "F",
    PartCategory.BASE_PLATE: "B",
    PartCategory.FLANGE_PLATE: "F",
    PartCategory.GUSSET_PLATE: "G",
    PartCategory.COVER_PLATE: "C",
}


@dataclass
class PlannedPlateSideMark:
    part_name: str
    part_prefix: str
    category: PartCategory
    width_mm: float
    thickness_mm: float
    symbol: str
    size_mm: float = DEFAULT_SYMBOL_SIZE_MM
    offset_mm: float = DEFAULT_OFFSET_MM
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "part_name": self.part_name,
            "part_prefix": self.part_prefix,
            "category": self.category.value,
            "width_mm": self.width_mm,
            "thickness_mm": self.thickness_mm,
            "symbol": self.symbol,
            "size_mm": self.size_mm,
            "offset_mm": self.offset_mm,
            "reason": self.reason,
        }


@dataclass
class PlateSideMarkReport:
    marks: List[PlannedPlateSideMark] = field(default_factory=list)
    skipped_count: int = 0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "marks": [m.to_dict() for m in self.marks],
            "skipped_count": self.skipped_count,
            "notes": self.notes,
        }


class PlateSideMarkEngine:
    """Decides which plates receive a Plate Side Mark."""

    def evaluate(
        self,
        analysis: AssemblyAnalysis,
        mark_plan: MarkPlan,
        dimensions: List[PlannedDimension],
    ) -> PlateSideMarkReport:
        if not mark_plan.plate_side_mark_prefixes:
            return PlateSideMarkReport(notes=["plate_side_marks disabled in profile"])

        # Build a set of part names whose PLATE dimension was exaggerated strongly/medium
        exaggerated_parts: set[str] = set()
        for d in dimensions:
            if d.category.value == "PLATE" and d.exaggeration in (
                ExaggerationLevel.STRONG, ExaggerationLevel.MEDIUM,
            ):
                # Extract part name from source "part.WB1"
                src = d.source or ""
                if src.startswith("part."):
                    exaggerated_parts.add(src.split(".", 1)[1])

        marks: List[PlannedPlateSideMark] = []
        skipped = 0
        prefix_set = set(mark_plan.plate_side_mark_prefixes)

        if analysis.part_classification is None:
            return PlateSideMarkReport(notes=["no part classification available"])

        for cls in analysis.part_classification.classifications:
            if cls.category not in CATEGORY_SYMBOL:
                continue
            if cls.prefix not in prefix_set:
                skipped += 1
                continue

            # Find raw part
            raw = self._find_raw(analysis, cls.name)
            if raw is None:
                skipped += 1
                continue

            width = float(raw.get("width_mm", 0.0) or 0.0)
            thickness = float(raw.get("height_mm", 0.0) or 0.0)

            # Decision
            reason = ""
            if cls.name in exaggerated_parts:
                reason = "PLATE dimension exaggerated (strong/medium)"
            elif thickness > 0 and thickness < THIN_PLATE_MM:
                reason = f"thin plate {thickness:.1f}mm < {THIN_PLATE_MM}mm"
            elif thickness > 0 and width > 0 and (width / thickness) > SLENDER_RATIO:
                reason = f"slender plate w/t={width/thickness:.1f} > {SLENDER_RATIO}"
            else:
                # Default: still mark (rule says these prefixes are wanted)
                reason = "marked per profile rule"

            symbol = CATEGORY_SYMBOL[cls.category]
            marks.append(PlannedPlateSideMark(
                part_name=cls.name,
                part_prefix=cls.prefix,
                category=cls.category,
                width_mm=width,
                thickness_mm=thickness,
                symbol=symbol,
                size_mm=DEFAULT_SYMBOL_SIZE_MM,
                offset_mm=DEFAULT_OFFSET_MM,
                reason=reason,
            ))

        log.info(
            f"Plate side mark report: {len(marks)} marks generated, {skipped} skipped"
        )
        return PlateSideMarkReport(
            marks=marks,
            skipped_count=skipped,
        )

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    @staticmethod
    def _find_raw(analysis: AssemblyAnalysis, name: str) -> Optional[Dict]:
        if analysis.main_part and analysis.main_part.get("name") == name:
            return analysis.main_part
        for p in analysis.secondary_parts:
            if p.get("name") == name:
                return p
        return None


__all__ = [
    "THIN_PLATE_MM",
    "SLENDER_RATIO",
    "DEFAULT_SYMBOL_SIZE_MM",
    "DEFAULT_OFFSET_MM",
    "CATEGORY_SYMBOL",
    "PlannedPlateSideMark",
    "PlateSideMarkReport",
    "PlateSideMarkEngine",
]
