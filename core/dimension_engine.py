"""
Smart Dimension Engine.

Builds a list of planned dimensions from the DrawingPlan + AssemblyAnalysis.
Each dimension is classified into one of:
    OVERALL          — overall length / depth / height
    MAIN_STRUCTURAL  — main web / flange dimensions
    CONNECTION       — connection plate locations
    HOLE             — hole grid spacing + edge distances
    STIFFENER        — stiffener spacing
    PLATE            — individual plate dimensions

Each PlannedDimension carries:
    - category
    - label (e.g. "Overall Length", "Hole Grid A")
    - model_value_mm  (the actual length in the model)
    - paper_value_mm  (model_value_mm × 1/scale_factor, i.e. how long it
                       will appear on paper at the chosen scale)
    - exaggeration_decision (None | 'strong' | 'medium' | 'normal')
    - placement ('inside' | 'outside' | 'stagger')
    - source (which part/bolt it came from)

The Exaggeration Engine consumes paper_value_mm and the rule thresholds
to decide whether to exaggerate. The Placement Engine consumes the
exaggeration decision + nearby dimensions to decide inside/outside/stagger.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from core.assembly_analyzer import AssemblyAnalysis
from core.drawing_planner import DimensionPlan, DrawingPlan
from core.logger import get_logger

log = get_logger("core.dimension_engine")


# ----------------------------------------------------------------------
# Enums
# ----------------------------------------------------------------------
class DimensionCategory(str, Enum):
    OVERALL = "OVERALL"
    MAIN_STRUCTURAL = "MAIN_STRUCTURAL"
    CONNECTION = "CONNECTION"
    HOLE = "HOLE"
    STIFFENER = "STIFFENER"
    PLATE = "PLATE"


class DimensionPlacement(str, Enum):
    INSIDE = "inside"
    OUTSIDE = "outside"
    STAGGER = "stagger"


class ExaggerationLevel(str, Enum):
    NONE = "none"
    STRONG = "strong"
    MEDIUM = "medium"
    NORMAL = "normal"


# ----------------------------------------------------------------------
# PlannedDimension
# ----------------------------------------------------------------------
@dataclass
class PlannedDimension:
    category: DimensionCategory
    label: str
    model_value_mm: float
    paper_value_mm: float
    scale: str
    exaggeration: ExaggerationLevel = ExaggerationLevel.NONE
    placement: DimensionPlacement = DimensionPlacement.INSIDE
    source: str = ""        # part/bolt identifier
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category.value,
            "label": self.label,
            "model_value_mm": self.model_value_mm,
            "paper_value_mm": self.paper_value_mm,
            "scale": self.scale,
            "exaggeration": self.exaggeration.value,
            "placement": self.placement.value,
            "source": self.source,
            "notes": self.notes,
        }


# ----------------------------------------------------------------------
# Engine
# ----------------------------------------------------------------------
class DimensionEngine:
    """Builds PlannedDimension list from analysis + plan."""

    def build(
        self,
        analysis: AssemblyAnalysis,
        plan: DrawingPlan,
        scale: str,
    ) -> List[PlannedDimension]:
        scale_factor = self._scale_to_factor(scale)
        dims: List[PlannedDimension] = []
        dp = plan.dimensions

        # ---- OVERALL ----
        if dp.overall:
            dims.append(PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Length",
                model_value_mm=analysis.overall_length_mm,
                paper_value_mm=analysis.overall_length_mm / scale_factor,
                scale=scale,
                source="assembly.bounding_box",
            ))
            dims.append(PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Width",
                model_value_mm=analysis.overall_width_mm,
                paper_value_mm=analysis.overall_width_mm / scale_factor,
                scale=scale,
                source="assembly.bounding_box",
            ))
            dims.append(PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Height",
                model_value_mm=analysis.overall_height_mm,
                paper_value_mm=analysis.overall_height_mm / scale_factor,
                scale=scale,
                source="assembly.bounding_box",
            ))

        # ---- MAIN_STRUCTURAL (main part length + width + height) ----
        if dp.main_structural and analysis.main_part:
            mp = analysis.main_part
            for axis_label, val in [
                ("Length", float(mp.get("length_mm", 0.0))),
                ("Width", float(mp.get("width_mm", 0.0))),
                ("Height", float(mp.get("height_mm", 0.0))),
            ]:
                if val > 0:
                    dims.append(PlannedDimension(
                        category=DimensionCategory.MAIN_STRUCTURAL,
                        label=f"Main Part {axis_label}",
                        model_value_mm=val,
                        paper_value_mm=val / scale_factor,
                        scale=scale,
                        source=f"main_part.{mp.get('name', '')}",
                    ))

        # ---- PLATE (each plate's width × thickness) ----
        if dp.plate and analysis.part_classification:
            seen_plates: set[str] = set()
            for cls in analysis.part_classification.classifications:
                if cls.category.value not in (
                    "WEB_PLATE", "FP_PLATE", "BASE_PLATE",
                    "FLANGE_PLATE", "GUSSET_PLATE", "COVER_PLATE",
                ):
                    continue
                if cls.name in seen_plates:
                    continue
                seen_plates.add(cls.name)
                # Find raw part
                raw = self._find_raw(analysis, cls.name)
                if raw is None:
                    continue
                w = float(raw.get("width_mm", 0.0) or 0.0)
                t = float(raw.get("height_mm", 0.0) or 0.0)
                if w > 0:
                    dims.append(PlannedDimension(
                        category=DimensionCategory.PLATE,
                        label=f"{cls.name} Width",
                        model_value_mm=w,
                        paper_value_mm=w / scale_factor,
                        scale=scale,
                        source=f"part.{cls.name}",
                    ))
                if t > 0:
                    dims.append(PlannedDimension(
                        category=DimensionCategory.PLATE,
                        label=f"{cls.name} Thickness",
                        model_value_mm=t,
                        paper_value_mm=t / scale_factor,
                        scale=scale,
                        source=f"part.{cls.name}",
                        notes="small dimension - likely needs exaggeration",
                    ))

        # ---- STIFFENER (spacing estimated from count) ----
        if dp.stiffener and analysis.stiffener_count > 0 and analysis.overall_length_mm > 0:
            # Estimated stiffener spacing = overall length / (stiffener_count + 1)
            est_spacing = analysis.overall_length_mm / (analysis.stiffener_count + 1)
            dims.append(PlannedDimension(
                category=DimensionCategory.STIFFENER,
                label="Stiffener Spacing (typ.)",
                model_value_mm=est_spacing,
                paper_value_mm=est_spacing / scale_factor,
                scale=scale,
                source=f"derived from {analysis.stiffener_count} stiffeners",
                notes="estimated - replace with actual spacing when reading from Tekla",
            ))

        # ---- HOLE (per bolt group: diameter + standard spacing) ----
        if dp.hole:
            for bg in analysis.bolt_groups:
                dims.append(PlannedDimension(
                    category=DimensionCategory.HOLE,
                    label=f"Hole Diameter D{bg.diameter_mm:g}",
                    model_value_mm=bg.diameter_mm,
                    paper_value_mm=bg.diameter_mm / scale_factor,
                    scale=scale,
                    source=f"bolt_group.{bg.mark}",
                ))
                # Edge distance — assume 1.5× diameter as standard
                edge = bg.diameter_mm * 1.5
                dims.append(PlannedDimension(
                    category=DimensionCategory.HOLE,
                    label=f"Edge Distance D{bg.diameter_mm:g}",
                    model_value_mm=edge,
                    paper_value_mm=edge / scale_factor,
                    scale=scale,
                    source=f"bolt_group.{bg.mark}.edge",
                    notes="assumes 1.5×D edge distance",
                ))

        # ---- CONNECTION (estimated as 1/8 of overall length per side) ----
        if dp.connection and analysis.overall_length_mm > 0:
            conn = analysis.overall_length_mm / 8.0
            dims.append(PlannedDimension(
                category=DimensionCategory.CONNECTION,
                label="Connection Length (typ.)",
                model_value_mm=conn,
                paper_value_mm=conn / scale_factor,
                scale=scale,
                source="derived",
                notes="estimated",
            ))

        log.info(
            f"DimensionEngine built {len(dims)} dimensions "
            f"(overall={sum(1 for d in dims if d.category == DimensionCategory.OVERALL)}, "
            f"main={sum(1 for d in dims if d.category == DimensionCategory.MAIN_STRUCTURAL)}, "
            f"plate={sum(1 for d in dims if d.category == DimensionCategory.PLATE)}, "
            f"stiffener={sum(1 for d in dims if d.category == DimensionCategory.STIFFENER)}, "
            f"hole={sum(1 for d in dims if d.category == DimensionCategory.HOLE)}, "
            f"connection={sum(1 for d in dims if d.category == DimensionCategory.CONNECTION)})"
        )
        return dims

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _scale_to_factor(scale: str) -> float:
        """'1:20' -> 20.0"""
        try:
            _, denom = scale.split(":")
            return float(denom)
        except (ValueError, AttributeError):
            return 20.0  # safe default

    @staticmethod
    def _find_raw(analysis: AssemblyAnalysis, name: str) -> Optional[Dict[str, Any]]:
        if analysis.main_part and analysis.main_part.get("name") == name:
            return analysis.main_part
        for p in analysis.secondary_parts:
            if p.get("name") == name:
                return p
        return None


__all__ = [
    "DimensionCategory",
    "DimensionPlacement",
    "ExaggerationLevel",
    "PlannedDimension",
    "DimensionEngine",
]
