"""
Assembly Analyzer.

Takes a raw Tekla/Mock assembly snapshot and produces a structured
analysis report:
- Main part + secondary parts
- Bolt groups (count by diameter)
- Welds
- Profiles, materials
- Bounding box / overall dimensions
- Part classification summary (delegates to PartClassifier)
- Drawing-relevant flags (stiffener count, plate count, etc.)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.logger import get_logger
from core.part_classifier import (
    ClassificationReport,
    PartClassification,
    PartClassifier,
    get_classifier,
)
from tekla.tekla_adapter import AssemblySnapshot

log = get_logger("core.analyzer")


# ----------------------------------------------------------------------
# Result dataclasses
# ----------------------------------------------------------------------
@dataclass
class BoltGroupSummary:
    diameter_mm: float
    count: int
    grade: str = "—"
    bolt_type: str = "—"

    @property
    def mark(self) -> str:
        """Bolt mark like '7*D18' or '7*D18.0'."""
        d = int(self.diameter_mm) if self.diameter_mm.is_integer() else self.diameter_mm
        return f"{self.count}*D{d}"


@dataclass
class AssemblyAnalysis:
    """Structured analysis of a single assembly."""
    position: str
    name: str
    assembly_type: str
    bounding_box_mm: Tuple[float, float, float]
    overall_length_mm: float
    overall_width_mm: float
    overall_height_mm: float

    main_part: Optional[Dict[str, Any]] = None
    secondary_parts: List[Dict[str, Any]] = field(default_factory=list)

    part_count: int = 0
    bolt_count: int = 0
    weld_count: int = 0

    profile_summary: Dict[str, int] = field(default_factory=dict)
    material_summary: Dict[str, int] = field(default_factory=dict)
    bolt_groups: List[BoltGroupSummary] = field(default_factory=list)

    part_classification: Optional[ClassificationReport] = None

    # Drawing-relevant derived flags
    stiffener_count: int = 0
    plate_count: int = 0
    has_unknown_parts: bool = False

    # Pretty-printed summary strings
    parts_summary_lines: List[str] = field(default_factory=list)
    bolts_summary_lines: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "position": self.position,
            "name": self.name,
            "assembly_type": self.assembly_type,
            "bounding_box_mm": list(self.bounding_box_mm),
            "overall_length_mm": self.overall_length_mm,
            "overall_width_mm": self.overall_width_mm,
            "overall_height_mm": self.overall_height_mm,
            "part_count": self.part_count,
            "bolt_count": self.bolt_count,
            "weld_count": self.weld_count,
            "profile_summary": self.profile_summary,
            "material_summary": self.material_summary,
            "bolt_groups": [
                {
                    "diameter_mm": bg.diameter_mm,
                    "count": bg.count,
                    "grade": bg.grade,
                    "bolt_type": bg.bolt_type,
                    "mark": bg.mark,
                }
                for bg in self.bolt_groups
            ],
            "stiffener_count": self.stiffener_count,
            "plate_count": self.plate_count,
            "has_unknown_parts": self.has_unknown_parts,
            "parts_summary_lines": self.parts_summary_lines,
            "bolts_summary_lines": self.bolts_summary_lines,
        }


# ----------------------------------------------------------------------
# Analyzer
# ----------------------------------------------------------------------
class AssemblyAnalyzer:
    """Parses a raw AssemblySnapshot (or MockAssembly or AssemblyInfo) into an AssemblyAnalysis."""

    def __init__(self, classifier: Optional[PartClassifier] = None) -> None:
        self.classifier = classifier or get_classifier()

    def analyze(self, snapshot: AssemblySnapshot) -> AssemblyAnalysis:
        raw = snapshot.raw
        parts = list(getattr(raw, "parts", []) or [])
        bolts = list(getattr(raw, "bolts", []) or [])
        welds = list(getattr(raw, "welds", []) or [])

        bbox = tuple(getattr(raw, "bounding_box_mm", (0.0, 0.0, 0.0)))
        length, width, height = (float(bbox[0]), float(bbox[1]), float(bbox[2]))

        # Main / secondary split
        main_part = None
        secondary: List[Dict[str, Any]] = []
        for p in parts:
            entry = self._part_to_dict(p)
            if getattr(p, "is_main_part", False) and main_part is None:
                main_part = entry
            else:
                secondary.append(entry)

        # Profile / material summary
        profile_summary: Dict[str, int] = {}
        material_summary: Dict[str, int] = {}
        for p in parts:
            prof = getattr(p, "profile", "") or "—"
            mat = getattr(p, "material", "") or "—"
            profile_summary[prof] = profile_summary.get(prof, 0) + 1
            material_summary[mat] = material_summary.get(mat, 0) + 1

        # Bolt groups: aggregate by diameter+grade
        bolt_groups = self._aggregate_bolts(bolts)

        # Part classification
        part_names = [getattr(p, "name", "") for p in parts]
        cls_report = self.classifier.report_for(snapshot.position, part_names)

        # Derived flags
        stiffener_count = cls_report.by_category.get("STIFFENERS", 0)
        plate_count = (
            cls_report.by_category.get("WEB_PLATE", 0)
            + cls_report.by_category.get("FP_PLATE", 0)
            + cls_report.by_category.get("BASE_PLATE", 0)
            + cls_report.by_category.get("FLANGE_PLATE", 0)
            + cls_report.by_category.get("GUSSET_PLATE", 0)
            + cls_report.by_category.get("COVER_PLATE", 0)
        )

        parts_lines = self._format_parts_summary(cls_report)
        bolts_lines = [bg.mark for bg in bolt_groups]

        analysis = AssemblyAnalysis(
            position=snapshot.position,
            name=snapshot.name,
            assembly_type=snapshot.assembly_type,
            bounding_box_mm=(length, width, height),
            overall_length_mm=length,
            overall_width_mm=width,
            overall_height_mm=height,
            main_part=main_part,
            secondary_parts=secondary,
            part_count=len(parts),
            bolt_count=sum(bg.count for bg in bolt_groups),
            weld_count=len(welds),
            profile_summary=profile_summary,
            material_summary=material_summary,
            bolt_groups=bolt_groups,
            part_classification=cls_report,
            stiffener_count=stiffener_count,
            plate_count=plate_count,
            has_unknown_parts=bool(cls_report.unknown_parts),
            parts_summary_lines=parts_lines,
            bolts_summary_lines=bolts_lines,
        )

        log.info(
            f"Analyzed {snapshot.position}: parts={analysis.part_count} "
            f"bolts={analysis.bolt_count} stiffeners={analysis.stiffener_count} "
            f"plates={analysis.plate_count} unknown_parts={analysis.has_unknown_parts}"
        )
        return analysis

    def analyze_info(self, info: "AssemblyInfo") -> AssemblyAnalysis:
        """
        Build an AssemblyAnalysis from a rich AssemblyInfo domain model.

        This is the preferred path for real Tekla data — it avoids
        re-fetching parts/bolts from the snapshot's raw object.
        """
        # Convert PartInfo list to plain dicts for the analysis
        parts = info.all_parts()
        main_part_dict = None
        secondary_dicts: List[Dict[str, Any]] = []
        for p in parts:
            entry = {
                "identifier": p.identifier,
                "name": p.name,
                "prefix": p.prefix,
                "number": p.number,
                "profile": p.profile,
                "material": p.material,
                "length_mm": p.length_mm,
                "width_mm": p.width_mm,
                "height_mm": p.height_mm,
                "thickness_mm": p.thickness_mm,
                "weight_kg": p.weight_kg,
                "class_name": p.class_name,
                "is_main_part": p.is_main_part,
            }
            if p.is_main_part and main_part_dict is None:
                main_part_dict = entry
            else:
                secondary_dicts.append(entry)

        # Profile / material summary
        profile_summary: Dict[str, int] = {}
        material_summary: Dict[str, int] = {}
        for p in parts:
            prof = p.profile or "—"
            mat = p.material or "—"
            profile_summary[prof] = profile_summary.get(prof, 0) + 1
            material_summary[mat] = material_summary.get(mat, 0) + 1

        # Bolt groups: convert BoltGroupInfo → BoltGroupSummary
        bolt_groups: List[BoltGroupSummary] = []
        for bg in info.bolt_groups:
            bolt_groups.append(BoltGroupSummary(
                diameter_mm=bg.diameter_mm,
                count=bg.count,
                grade=bg.grade or "—",
                bolt_type=bg.bolt_type or "—",
            ))

        # Part classification
        part_names = [p.name for p in parts]
        cls_report = self.classifier.report_for(info.position, part_names)

        # Derived flags
        stiffener_count = cls_report.by_category.get("STIFFENERS", 0)
        plate_count = (
            cls_report.by_category.get("WEB_PLATE", 0)
            + cls_report.by_category.get("FP_PLATE", 0)
            + cls_report.by_category.get("BASE_PLATE", 0)
            + cls_report.by_category.get("FLANGE_PLATE", 0)
            + cls_report.by_category.get("GUSSET_PLATE", 0)
            + cls_report.by_category.get("COVER_PLATE", 0)
        )

        parts_lines = self._format_parts_summary(cls_report)
        bolts_lines = [bg.mark for bg in bolt_groups]

        length, width, height = info.bounding_box_mm

        analysis = AssemblyAnalysis(
            position=info.position,
            name=info.name or info.position,
            assembly_type=info.assembly_type,
            bounding_box_mm=(float(length), float(width), float(height)),
            overall_length_mm=float(length),
            overall_width_mm=float(width),
            overall_height_mm=float(height),
            main_part=main_part_dict,
            secondary_parts=secondary_dicts,
            part_count=info.part_count,
            bolt_count=info.bolt_count,
            weld_count=len(info.welds),
            profile_summary=profile_summary,
            material_summary=material_summary,
            bolt_groups=bolt_groups,
            part_classification=cls_report,
            stiffener_count=stiffener_count,
            plate_count=plate_count,
            has_unknown_parts=bool(cls_report.unknown_parts),
            parts_summary_lines=parts_lines,
            bolts_summary_lines=bolts_lines,
        )

        log.info(
            f"Analyzed {info.position} (AssemblyInfo): parts={analysis.part_count} "
            f"bolts={analysis.bolt_count} stiffeners={analysis.stiffener_count} "
            f"plates={analysis.plate_count} unknown_parts={analysis.has_unknown_parts}"
        )
        return analysis

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _part_to_dict(part: Any) -> Dict[str, Any]:
        return {
            "identifier": getattr(part, "identifier", ""),
            "name": getattr(part, "name", ""),
            "prefix": getattr(part, "prefix", ""),
            "number": getattr(part, "number", 0),
            "profile": getattr(part, "profile", ""),
            "material": getattr(part, "material", ""),
            "length_mm": getattr(part, "length_mm", 0.0),
            "width_mm": getattr(part, "width_mm", 0.0),
            "height_mm": getattr(part, "height_mm", 0.0),
            "is_main_part": bool(getattr(part, "is_main_part", False)),
        }

    @staticmethod
    def _aggregate_bolts(bolts: List[Any]) -> List[BoltGroupSummary]:
        """Group bolts by (diameter, grade) and sum counts."""
        groups: Dict[Tuple[float, str, str], BoltGroupSummary] = {}
        for b in bolts:
            diameter = float(getattr(b, "diameter_mm", 0.0) or 0.0)
            count = int(getattr(b, "count", 0) or 0)
            grade = getattr(b, "grade", "—") or "—"
            btype = getattr(b, "bolt_type", "—") or "—"
            key = (diameter, grade, btype)
            if key in groups:
                groups[key].count += count
            else:
                groups[key] = BoltGroupSummary(
                    diameter_mm=diameter,
                    count=count,
                    grade=grade,
                    bolt_type=btype,
                )
        # Sort by diameter then count for stable output
        return sorted(groups.values(), key=lambda g: (g.diameter_mm, -g.count))

    @staticmethod
    def _format_parts_summary(report: ClassificationReport) -> List[str]:
        """Lines like: 'WB = 2', 'FP = 4', etc., sorted by count desc."""
        if not report.by_category:
            return []
        # Map category -> short prefix label (WB, FP, ...)
        cat_to_label = {
            "WEB_PLATE": "WB",
            "FP_PLATE": "FP",
            "BASE_PLATE": "BP",
            "FLANGE_PLATE": "FG",
            "STIFFENERS": "ST",
            "RIB": "RB",
            "GUSSET_PLATE": "GP",
            "COVER_PLATE": "CPL",
            "SPACER": "SPC",
            "OTHER": "NU",
            "UNKNOWN": "??",
        }
        items = sorted(
            report.by_category.items(),
            key=lambda kv: (-kv[1], kv[0]),
        )
        lines = []
        for cat, count in items:
            label = cat_to_label.get(cat, cat)
            lines.append(f"{label} = {count}")
        return lines


# ----------------------------------------------------------------------
# Module-level singleton
# ----------------------------------------------------------------------
_analyzer: Optional[AssemblyAnalyzer] = None


def get_analyzer() -> AssemblyAnalyzer:
    global _analyzer
    if _analyzer is None:
        _analyzer = AssemblyAnalyzer()
    return _analyzer


__all__ = [
    "BoltGroupSummary",
    "AssemblyAnalysis",
    "AssemblyAnalyzer",
    "get_analyzer",
]
