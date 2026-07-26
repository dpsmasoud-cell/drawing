"""
Parts Table Builder.

Builds a parts table from the AssemblyAnalysis. The table rows are
deterministic (sorted by Mark) and columns are configurable via RuleSet.

Tekla 2024 API summary:
    - Tekla.Structures.Drawing.Table
    - Tekla.Structures.Drawing.TableRow
    - Or use Tekla's native parts table via drawing.Add(Table)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from core.assembly_analyzer import AssemblyAnalysis
from core.drawing_planner import TablePlan
from core.logger import get_logger

log = get_logger("core.parts_table")


@dataclass
class TableRow:
    mark: str
    profile: str
    count: int
    length_mm: float
    material: str = ""


@dataclass
class PartsTableSpec:
    """Serializable parts-table definition consumed by the Drawing Builder."""
    columns: List[str] = field(default_factory=lambda: ["Mark", "Profile", "No.", "Length"])
    rows: List[TableRow] = field(default_factory=list)
    enabled: bool = True
    position: str = "bottom_right"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "columns": self.columns,
            "rows": [
                {
                    "mark": r.mark,
                    "profile": r.profile,
                    "count": r.count,
                    "length_mm": r.length_mm,
                    "material": r.material,
                }
                for r in self.rows
            ],
            "enabled": self.enabled,
            "position": self.position,
        }


class PartsTableBuilder:
    """Builds a PartsTableSpec from AssemblyAnalysis + TablePlan."""

    def build(
        self,
        analysis: AssemblyAnalysis,
        plan: TablePlan,
    ) -> PartsTableSpec:
        if not plan.enabled:
            return PartsTableSpec(columns=plan.columns, rows=[], enabled=False)

        # Aggregate parts by (mark_prefix, profile, length, material)
        # Mark comes from the classifier: WB/{number}, FP/{number}, ...
        # Group parts with identical (profile, length, material) under one Mark.
        groups: Dict[tuple, TableRow] = {}
        if analysis.part_classification is None:
            return PartsTableSpec(columns=plan.columns, rows=[], enabled=True)

        for cls in analysis.part_classification.classifications:
            # Find the raw part to extract profile / material / length
            raw = next(
                (p for p in (analysis.secondary_parts + ([analysis.main_part] if analysis.main_part else []))
                 if p.get("name") == cls.name),
                None,
            )
            if raw is None:
                continue
            key = (cls.prefix, raw.get("profile", ""), raw.get("length_mm", 0.0), raw.get("material", ""))
            if key in groups:
                groups[key].count += 1
            else:
                groups[key] = TableRow(
                    mark=cls.mark,
                    profile=raw.get("profile", ""),
                    count=1,
                    length_mm=float(raw.get("length_mm", 0.0)),
                    material=raw.get("material", ""),
                )

        # Sort by mark for stable output
        rows = sorted(groups.values(), key=lambda r: r.mark)
        log.info(f"Parts table built: {len(rows)} unique rows, columns={plan.columns}")
        return PartsTableSpec(columns=plan.columns, rows=rows, enabled=True, position=plan.position)

    # ------------------------------------------------------------------
    # Tekla live application
    # ------------------------------------------------------------------
    def apply_to_tekla(self, spec: PartsTableSpec, drawing: Any) -> bool:
        """
        Create a parts table on the given Tekla drawing.

        TODO: adjust to Tekla 2024 API - use Tekla.Structures.Drawing.Table
        with rows built from spec.rows.
        """
        if not spec.enabled:
            return False
        try:
            # table = Table(...)
            # drawing.Add(table)
            log.warning(
                "apply_to_tekla() not yet wired to live Tekla API - "
                "use # TODO: adjust to Tekla 2024 API in production."
            )
            return True
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create parts table: {exc}")
            return False


__all__ = ["TableRow", "PartsTableSpec", "PartsTableBuilder"]
