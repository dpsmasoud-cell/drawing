"""
Drawing Planner.

Builds a structured DrawingPlan BEFORE the Drawing Builder touches Tekla.
The plan captures every decision:
    - assembly snapshot + analysis summary
    - active rule profile name + RuleSet
    - paper size + scale (from RuleSet, can be overridden later by Smart Paper/Scale)
    - ordered list of planned views (FRONT / TOP / SIDE / SECTION_A / ...)
    - dimension plan (which dimension categories are enabled)
    - mark plan (part marks, bolt marks, plate-side marks)
    - table plan (columns + position)
    - title block plan (fields)

The Drawing Builder consumes a DrawingPlan and turns it into a real Tekla
Assembly Drawing (or updates the QGraphicsScene preview when running without
Tekla).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.logger import get_logger
from core.rule_engine import RuleSet, get_rule_engine
from tekla.tekla_adapter import AssemblySnapshot

log = get_logger("core.planner")


# ----------------------------------------------------------------------
# Plan dataclasses
# ----------------------------------------------------------------------
@dataclass
class PlannedView:
    """One view that will be created on the drawing."""
    name: str                # FRONT / SIDE / TOP / SECTION_A / DETAIL_A
    view_kind: str           # "main" | "section" | "detail"
    view_direction: str      # FRONT / SIDE / TOP
    hidden_lines: bool = False
    show_holes: bool = True
    show_bolts: bool = True
    show_welds: bool = False
    scale_override: Optional[str] = None  # None = inherit from plan
    label: str = ""          # display label e.g. "A-A"
    notes: str = ""


@dataclass
class DimensionPlan:
    overall: bool = True
    main_structural: bool = True
    connection: bool = True
    hole: bool = True
    stiffener: bool = True
    plate: bool = True
    exaggeration_threshold_mm: float = 5.0
    exaggeration_levels: Dict[str, float] = field(default_factory=dict)


@dataclass
class MarkPlan:
    part_marks: bool = True
    bolt_marks: bool = True
    plate_side_mark_prefixes: List[str] = field(default_factory=list)
    collision_detection: bool = True
    grouping: bool = False
    group_threshold: int = 3


@dataclass
class TablePlan:
    enabled: bool = True
    columns: List[str] = field(default_factory=lambda: ["Mark", "Profile", "No.", "Length"])
    position: str = "bottom_right"  # Tekla standard placement


@dataclass
class TitleBlockPlan:
    enabled: bool = True
    fields: List[str] = field(default_factory=lambda: [
        "drawing_title", "assembly_position", "project",
        "date", "scale", "drawn_by",
    ])
    drawing_title: str = ""
    project: str = ""
    drawn_by: str = ""


@dataclass
class DrawingPlan:
    """The full plan consumed by Drawing Builder + Preview."""
    # Source
    assembly_position: str
    assembly_name: str
    assembly_type: str
    overall_length_mm: float
    overall_width_mm: float
    overall_height_mm: float
    part_count: int
    bolt_count: int
    stiffener_count: int
    plate_count: int
    has_unknown_parts: bool

    # Rule profile
    profile_name: str
    ruleset: Optional[RuleSet] = None

    # Plan decisions
    paper_size: str = "A4"
    scale: str = "1:20"
    views: List[PlannedView] = field(default_factory=list)
    dimensions: DimensionPlan = field(default_factory=DimensionPlan)
    marks: MarkPlan = field(default_factory=MarkPlan)
    table: TablePlan = field(default_factory=TablePlan)
    title_block: TitleBlockPlan = field(default_factory=TitleBlockPlan)

    # Density / QA hints (filled in by Layout Optimizer in Phase 6)
    density_score: float = 0.0
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "assembly_position": self.assembly_position,
            "assembly_name": self.assembly_name,
            "assembly_type": self.assembly_type,
            "overall_length_mm": self.overall_length_mm,
            "overall_width_mm": self.overall_width_mm,
            "overall_height_mm": self.overall_height_mm,
            "part_count": self.part_count,
            "bolt_count": self.bolt_count,
            "stiffener_count": self.stiffener_count,
            "plate_count": self.plate_count,
            "has_unknown_parts": self.has_unknown_parts,
            "profile_name": self.profile_name,
            "paper_size": self.paper_size,
            "scale": self.scale,
            "views": [
                {
                    "name": v.name,
                    "view_kind": v.view_kind,
                    "view_direction": v.view_direction,
                    "hidden_lines": v.hidden_lines,
                    "show_holes": v.show_holes,
                    "show_bolts": v.show_bolts,
                    "show_welds": v.show_welds,
                    "scale_override": v.scale_override,
                    "label": v.label,
                    "notes": v.notes,
                }
                for v in self.views
            ],
            "dimensions": self.dimensions.__dict__,
            "marks": self.marks.__dict__,
            "table": self.table.__dict__,
            "title_block": self.title_block.__dict__,
            "density_score": self.density_score,
            "notes": self.notes,
        }


# ----------------------------------------------------------------------
# Planner
# ----------------------------------------------------------------------
class DrawingPlanner:
    """Builds a DrawingPlan from an AssemblyAnalysis + RuleSet."""

    def __init__(self) -> None:
        self.engine = get_rule_engine()

    def plan(
        self,
        snapshot: AssemblySnapshot,
        analysis: AssemblyAnalysis,
        profile_name: Optional[str] = None,
        paper_override: Optional[str] = None,
        scale_override: Optional[str] = None,
    ) -> DrawingPlan:
        # Auto-pick a profile based on assembly type if not provided
        if not profile_name:
            profile_name = self._profile_for_type(analysis.assembly_type)
        ruleset = self.engine.load_profile(profile_name)

        paper = paper_override or ruleset.paper_size
        scale = scale_override or ruleset.scale

        # Build planned views
        views = self._build_views(ruleset)

        # Build dimension plan
        dims = self._build_dimensions(ruleset)

        # Build mark plan
        marks = self._build_marks(ruleset)

        # Build table + title block
        table = self._build_table(ruleset)
        title = self._build_title(ruleset, snapshot)

        plan = DrawingPlan(
            assembly_position=snapshot.position,
            assembly_name=snapshot.name,
            assembly_type=snapshot.assembly_type,
            overall_length_mm=analysis.overall_length_mm,
            overall_width_mm=analysis.overall_width_mm,
            overall_height_mm=analysis.overall_height_mm,
            part_count=analysis.part_count,
            bolt_count=analysis.bolt_count,
            stiffener_count=analysis.stiffener_count,
            plate_count=analysis.plate_count,
            has_unknown_parts=analysis.has_unknown_parts,
            profile_name=profile_name,
            ruleset=ruleset,
            paper_size=paper,
            scale=scale,
            views=views,
            dimensions=dims,
            marks=marks,
            table=table,
            title_block=title,
        )

        log.info(
            f"Drawing plan created: {plan.assembly_position} "
            f"paper={paper} scale={scale} views={len(views)} "
            f"dims_enabled={sum([dims.overall, dims.main_structural, dims.connection, dims.hole, dims.stiffener, dims.plate])}/6"
        )
        return plan

    # ------------------------------------------------------------------
    # Internal builders
    # ------------------------------------------------------------------
    @staticmethod
    def _profile_for_type(assembly_type: str) -> str:
        mapping = {
            "PLATE_GIRDER": "plate_girder",
            "COLUMN": "column",
            "RAFTER": "rafter",
            "WALLPOST": "wallpost",
            "JOIST": "joist",
        }
        return mapping.get(assembly_type, "plate_girder")  # safe default

    @staticmethod
    def _build_views(ruleset: RuleSet) -> List[PlannedView]:
        views: List[PlannedView] = []
        for vname in ruleset.views:
            rule = ruleset.get_view_rule(vname)
            if rule is None:
                # Section / detail / unknown - use defaults
                kind = "section" if vname.startswith("SECTION") else (
                    "detail" if vname.startswith("DETAIL") else "main"
                )
                views.append(PlannedView(
                    name=vname,
                    view_kind=kind,
                    view_direction=vname,
                    hidden_lines=False,
                    show_holes=True,
                    show_bolts=True,
                    show_welds=False,
                    label=vname.replace("_", "-"),
                ))
            else:
                views.append(PlannedView(
                    name=vname,
                    view_kind="main",
                    view_direction=rule.view_direction,
                    hidden_lines=rule.hidden_lines,
                    show_holes=rule.show_holes,
                    show_bolts=rule.show_bolts,
                    show_welds=rule.show_welds,
                    label=vname,
                ))
        return views

    @staticmethod
    def _build_dimensions(ruleset: RuleSet) -> DimensionPlan:
        # Map profile dimension toggles -> DimensionPlan
        dims = ruleset.dimensions or {}
        return DimensionPlan(
            overall=bool(dims.get("overall_length", True) or dims.get("overall", True)),
            main_structural=bool(dims.get("main_structural", True)),
            connection=bool(dims.get("connection", True)),
            hole=bool(dims.get("hole_grid", True) or dims.get("hole", True)),
            stiffener=bool(dims.get("stiffener_spacing", True) or dims.get("stiffener", True)),
            plate=bool(dims.get("flange_width", False) or dims.get("plate", True)),
            exaggeration_threshold_mm=ruleset.exaggeration_threshold_mm,
            exaggeration_levels=ruleset.exaggeration_levels,
        )

    @staticmethod
    def _build_marks(ruleset: RuleSet) -> MarkPlan:
        m = ruleset.marks or {}
        return MarkPlan(
            part_marks=bool(m.get("part_marks", True)),
            bolt_marks=bool(m.get("bolt_marks", True)),
            plate_side_mark_prefixes=ruleset.plate_side_mark_prefixes(),
            collision_detection=bool(m.get("collision_detection", True)),
            grouping=ruleset.mark_grouping_enabled(),
            group_threshold=ruleset.mark_grouping_threshold(),
        )

    @staticmethod
    def _build_table(ruleset: RuleSet) -> TablePlan:
        t = ruleset.table or {}
        return TablePlan(
            enabled=bool(t.get("enabled", True)),
            columns=list(t.get("columns", []) or ["Mark", "Profile", "No.", "Length"]),
            position="bottom_right",
        )

    @staticmethod
    def _build_title(ruleset: RuleSet, snapshot: AssemblySnapshot) -> TitleBlockPlan:
        tb = ruleset.title_block or {}
        return TitleBlockPlan(
            enabled=bool(tb.get("enabled", True)),
            fields=list(tb.get("fields", []) or [
                "drawing_title", "assembly_position", "project",
                "date", "scale", "drawn_by",
            ]),
            drawing_title=f"{snapshot.assembly_type.title()} Assembly",
            project="",
            drawn_by="",
        )


# ----------------------------------------------------------------------
# Module-level singleton
# ----------------------------------------------------------------------
_planner: Optional[DrawingPlanner] = None


def get_planner() -> DrawingPlanner:
    global _planner
    if _planner is None:
        _planner = DrawingPlanner()
    return _planner


__all__ = [
    "PlannedView",
    "DimensionPlan",
    "MarkPlan",
    "TablePlan",
    "TitleBlockPlan",
    "DrawingPlan",
    "DrawingPlanner",
    "get_planner",
]
