"""
Title Block Builder.

Builds the title-block data dictionary that the Drawing Builder applies
to the Tekla drawing's title block. Uses Tekla's native title-block
attributes when running live.

Tekla 2024 API summary:
    - Tekla.Structures.Drawing.Drawing.SetTitle(name, value)
    - Title block fields depend on the .tpl template
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.drawing_planner import TitleBlockPlan
from core.logger import get_logger

log = get_logger("core.title_block")


@dataclass
class TitleBlockSpec:
    enabled: bool = True
    fields: List[str] = field(default_factory=list)
    values: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "fields": self.fields,
            "values": self.values,
        }


class TitleBlockBuilder:
    """Builds a TitleBlockSpec from analysis + plan."""

    def build(
        self,
        analysis: AssemblyAnalysis,
        plan: TitleBlockPlan,
        scale: str,
        profile_name: str,
    ) -> TitleBlockSpec:
        if not plan.enabled:
            return TitleBlockSpec(enabled=False, fields=plan.fields, values={})

        values: Dict[str, str] = {
            "drawing_title": plan.drawing_title or f"{analysis.assembly_type.title()} Assembly",
            "assembly_position": analysis.position,
            "assembly_name": analysis.name,
            "assembly_type": analysis.assembly_type,
            "project": plan.project or "(no project)",
            "date": datetime.now().strftime("%Y-%m-%d"),
            "scale": scale,
            "drawn_by": plan.drawn_by or "",
            "profile": profile_name,
            "paper_size": "",
            "part_count": str(analysis.part_count),
            "bolt_count": str(analysis.bolt_count),
            "stiffener_count": str(analysis.stiffener_count),
            "overall_length_mm": f"{analysis.overall_length_mm:.0f}",
            "overall_width_mm": f"{analysis.overall_width_mm:.0f}",
            "overall_height_mm": f"{analysis.overall_height_mm:.0f}",
        }
        log.info(f"Title block built: {len(values)} fields populated")
        return TitleBlockSpec(enabled=True, fields=plan.fields, values=values)

    # ------------------------------------------------------------------
    # Tekla live application
    # ------------------------------------------------------------------
    def apply_to_tekla(self, spec: TitleBlockSpec, drawing: Any) -> bool:
        """
        Apply title block values to the Tekla drawing.

        TODO: adjust to Tekla 2024 API - use drawing.SetTitle(field, value)
        for each entry in spec.values.
        """
        if not spec.enabled:
            return False
        try:
            # for k, v in spec.values.items():
            #     drawing.SetTitle(k, v)
            log.warning(
                "apply_to_tekla() not yet wired to live Tekla API - "
                "use # TODO: adjust to Tekla 2024 API in production."
            )
            return True
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to apply title block: {exc}")
            return False


__all__ = ["TitleBlockSpec", "TitleBlockBuilder"]
