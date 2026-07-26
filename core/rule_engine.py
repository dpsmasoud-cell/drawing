"""
Rule Engine.

Loads a JSON rule profile (e.g. plate_girder.json) merged on top of
default_rules.json and exposes a typed RuleSet that the drawing planner
and downstream engines consult.

Architecture:
    default_rules.json
        ↓ (deep-merged)
    profiles/<name>.json
        ↓
    RuleSet (typed, immutable view)

The RuleSet provides structured access to:
    - view_rules (FRONT/SIDE/TOP + hidden_lines/show_holes/show_bolts)
    - dimension_rules (overall/main/connection/hole/stiffener/plate)
    - exaggeration thresholds
    - mark_rules (part/bolt/plate-side marks, grouping)
    - paper_sizes + scale_options
    - section_view_rules + detail_view_rules
    - table + title_block config
    - density_thresholds
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.config import get_config_manager
from core.logger import get_logger

log = get_logger("core.rules")


# ----------------------------------------------------------------------
# Typed view of a single view rule (FRONT / SIDE / TOP / ...)
# ----------------------------------------------------------------------
@dataclass
class ViewRule:
    name: str
    hidden_lines: bool = False
    show_holes: bool = True
    show_bolts: bool = True
    show_welds: bool = False
    view_direction: str = "FRONT"


# ----------------------------------------------------------------------
# Typed view of a section / detail rule block
# ----------------------------------------------------------------------
@dataclass
class SectionViewRule:
    enabled: bool = False
    min_stiffeners_for_section: int = 99
    preferred_position: str = "mid_span"


@dataclass
class DetailViewRule:
    enabled: bool = False
    bolt_density_threshold: int = 6
    preferred_regions: List[str] = field(default_factory=list)


# ----------------------------------------------------------------------
# Top-level RuleSet
# ----------------------------------------------------------------------
@dataclass
class RuleSet:
    profile_name: str
    assembly_prefix: str = ""
    assembly_type: str = "UNKNOWN"
    paper_size: str = "A4"
    scale: str = "1:20"
    views: List[str] = field(default_factory=list)
    view_rules: Dict[str, ViewRule] = field(default_factory=dict)
    section_view_rules: SectionViewRule = field(default_factory=SectionViewRule)
    detail_view_rules: DetailViewRule = field(default_factory=DetailViewRule)
    dimensions: Dict[str, bool] = field(default_factory=dict)
    marks: Dict[str, Any] = field(default_factory=dict)
    table: Dict[str, Any] = field(default_factory=dict)
    title_block: Dict[str, Any] = field(default_factory=dict)
    paper_sizes: Dict[str, Dict[str, int]] = field(default_factory=dict)
    scale_options: List[str] = field(default_factory=list)
    density_thresholds: Dict[str, int] = field(default_factory=dict)
    exaggeration_threshold_mm: float = 5.0
    exaggeration_levels: Dict[str, float] = field(default_factory=dict)

    # Convenience getters -------------------------------------------------
    def get_view_rule(self, view_name: str) -> Optional[ViewRule]:
        return self.view_rules.get(view_name.upper())

    def has_dimension(self, key: str) -> bool:
        return bool(self.dimensions.get(key, False))

    def plate_side_mark_prefixes(self) -> List[str]:
        v = self.marks.get("plate_side_marks", [])
        if isinstance(v, bool):
            return [] if not v else ["FP", "WB", "BP", "FG"]
        if isinstance(v, list):
            return [str(x) for x in v]
        return []

    def mark_grouping_threshold(self) -> int:
        # Default 3 if not specified (comes from default_rules.json)
        return int(self.marks.get("group_threshold", 3))

    def mark_grouping_enabled(self) -> bool:
        return bool(self.marks.get("group_similar_stiffeners", False)) or bool(
            self.marks.get("mark_grouping", False)
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_name": self.profile_name,
            "assembly_prefix": self.assembly_prefix,
            "assembly_type": self.assembly_type,
            "paper_size": self.paper_size,
            "scale": self.scale,
            "views": self.views,
            "view_rules": {k: v.__dict__ for k, v in self.view_rules.items()},
            "section_view_rules": self.section_view_rules.__dict__,
            "detail_view_rules": self.detail_view_rules.__dict__,
            "dimensions": self.dimensions,
            "marks": self.marks,
            "table": self.table,
            "title_block": self.title_block,
            "paper_sizes": self.paper_sizes,
            "scale_options": self.scale_options,
            "density_thresholds": self.density_thresholds,
            "exaggeration_threshold_mm": self.exaggeration_threshold_mm,
            "exaggeration_levels": self.exaggeration_levels,
        }


# ----------------------------------------------------------------------
# Engine
# ----------------------------------------------------------------------
class RuleEngine:
    """Loads + merges rule JSON and produces a typed RuleSet."""

    def __init__(self) -> None:
        self.cfg = get_config_manager()

    def list_profiles(self) -> List[str]:
        return self.cfg.list_profiles()

    def load_profile(self, name: str) -> RuleSet:
        default = self.cfg.default_rules()
        profile = self.cfg.profile(name)

        if not profile:
            log.warning(f"Profile '{name}' not found - using defaults only")
            profile = {"profile_name": name}

        # Deep-merge: profile overrides default at each key
        merged = _deep_merge(default, profile)
        return self._build_ruleset(name, merged)

    # ------------------------------------------------------------------
    # Build typed RuleSet from merged dict
    # ------------------------------------------------------------------
    def _build_ruleset(self, name: str, data: Dict[str, Any]) -> RuleSet:
        # view_rules
        view_rules: Dict[str, ViewRule] = {}
        for vname, vdata in (data.get("view_rules") or {}).items():
            view_rules[vname.upper()] = ViewRule(
                name=vname.upper(),
                hidden_lines=bool(vdata.get("hidden_lines", False)),
                show_holes=bool(vdata.get("show_holes", True)),
                show_bolts=bool(vdata.get("show_bolts", True)),
                show_welds=bool(vdata.get("show_welds", False)),
                view_direction=str(vdata.get("view_direction", vname.upper())),
            )

        # section_view_rules
        sec_data = data.get("section_view_rules") or {}
        section_rules = SectionViewRule(
            enabled=bool(sec_data.get("enabled", False)),
            min_stiffeners_for_section=int(sec_data.get("min_stiffeners_for_section", 99)),
            preferred_position=str(sec_data.get("preferred_position", "mid_span")),
        )

        # detail_view_rules
        det_data = data.get("detail_view_rules") or {}
        detail_rules = DetailViewRule(
            enabled=bool(det_data.get("enabled", False)),
            bolt_density_threshold=int(det_data.get("bolt_density_threshold", 6)),
            preferred_regions=list(det_data.get("preferred_regions", []) or []),
        )

        # dimension rules
        dim_data = data.get("dimension_rules") or {}
        if "exaggeration_threshold_mm" in dim_data:
            exag_threshold = float(dim_data["exaggeration_threshold_mm"])
        else:
            exag_threshold = float(data.get("exaggeration_threshold_mm", 5.0))
        exag_levels = dim_data.get("exaggeration_levels") or {}

        # The dimensions block in profile is a flat dict of bools
        profile_dims = data.get("dimensions") or {}
        # If profile uses dimension_rules style (overall: true, ...), prefer that
        if not profile_dims and dim_data:
            profile_dims = {k: v for k, v in dim_data.items() if isinstance(v, bool)}

        # marks
        marks = data.get("marks") or {}

        # table + title_block
        table = data.get("table") or {}
        title_block = data.get("title_block") or {}

        # paper_sizes + scale_options (from defaults)
        paper_sizes = data.get("paper_sizes") or {}
        scale_options = data.get("scale_options") or []
        density_thresholds = data.get("density_thresholds") or {}

        # Build views list - profile.views if present, else from view_rules keys
        views = data.get("views") or list(view_rules.keys())

        return RuleSet(
            profile_name=name,
            assembly_prefix=str(data.get("assembly_prefix", "")),
            assembly_type=str(data.get("assembly_type", "UNKNOWN")),
            paper_size=str(data.get("paper_size", "A4")),
            scale=str(data.get("scale", "1:20")),
            views=[str(v) for v in views],
            view_rules=view_rules,
            section_view_rules=section_rules,
            detail_view_rules=detail_rules,
            dimensions=profile_dims,
            marks=marks,
            table=table,
            title_block=title_block,
            paper_sizes=paper_sizes,
            scale_options=scale_options,
            density_thresholds=density_thresholds,
            exaggeration_threshold_mm=exag_threshold,
            exaggeration_levels=exag_levels,
        )


# ----------------------------------------------------------------------
# Deep merge helper
# ----------------------------------------------------------------------
def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge `override` on top of `base`. Returns a new dict."""
    if not isinstance(base, dict) or not isinstance(override, dict):
        return override
    result: Dict[str, Any] = dict(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


# ----------------------------------------------------------------------
# Module-level singleton
# ----------------------------------------------------------------------
_engine: Optional[RuleEngine] = None


def get_rule_engine() -> RuleEngine:
    global _engine
    if _engine is None:
        _engine = RuleEngine()
    return _engine


__all__ = [
    "ViewRule",
    "SectionViewRule",
    "DetailViewRule",
    "RuleSet",
    "RuleEngine",
    "get_rule_engine",
]
