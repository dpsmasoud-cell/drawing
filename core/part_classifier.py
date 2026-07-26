"""
Part Classifier.

Classifies individual parts and assemblies using prefix rules.
The matching algorithm always selects the LONGEST matching prefix
(e.g. "CPL123" -> CPL = COVER_PLATE, not "C" or "CP").

Prefix tables are loaded from default_rules.json so they can be
extended without touching this file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from core.config import get_config_manager
from core.logger import get_logger

log = get_logger("core.classifier")


# ----------------------------------------------------------------------
# Enums
# ----------------------------------------------------------------------
class PartCategory(str, Enum):
    WEB_PLATE = "WEB_PLATE"
    FP_PLATE = "FP_PLATE"
    BASE_PLATE = "BASE_PLATE"
    FLANGE_PLATE = "FLANGE_PLATE"
    STIFFENERS = "STIFFENERS"
    RIB = "RIB"
    GUSSET_PLATE = "GUSSET_PLATE"
    COVER_PLATE = "COVER_PLATE"
    SPACER = "SPACER"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class AssemblyCategory(str, Enum):
    COLUMN = "COLUMN"
    WALLPOST = "WALLPOST"
    RAFTER = "RAFTER"
    PLATE_GIRDER = "PLATE_GIRDER"
    JOIST = "JOIST"
    STRUT = "STRUT"
    BRACE = "BRACE"
    UNKNOWN = "UNKNOWN"


# ----------------------------------------------------------------------
# Default prefix tables (used when default_rules.json has no overrides)
# ----------------------------------------------------------------------
DEFAULT_PART_PREFIXES: Dict[str, PartCategory] = {
    "WB":  PartCategory.WEB_PLATE,
    "FP":  PartCategory.FP_PLATE,
    "BP":  PartCategory.BASE_PLATE,
    "FG":  PartCategory.FLANGE_PLATE,
    "ST":  PartCategory.STIFFENERS,
    "RB":  PartCategory.RIB,
    "GP":  PartCategory.GUSSET_PLATE,
    "CPL": PartCategory.COVER_PLATE,
    "SPC": PartCategory.SPACER,
    "NU":  PartCategory.OTHER,
}

DEFAULT_ASSEMBLY_PREFIXES: Dict[str, AssemblyCategory] = {
    # Short-code prefixes (original spec)
    "CL_": AssemblyCategory.COLUMN,
    "WP_": AssemblyCategory.WALLPOST,
    "RF_": AssemblyCategory.RAFTER,
    "PG":  AssemblyCategory.PLATE_GIRDER,
    "J":   AssemblyCategory.JOIST,
    "STR": AssemblyCategory.STRUT,
    "BRV": AssemblyCategory.BRACE,
    "BRH": AssemblyCategory.BRACE,
    # Full-word prefixes (real-world Tekla models, e.g. Iran_Ofogh project)
    "COLUMN":     AssemblyCategory.COLUMN,
    "RAFTER":     AssemblyCategory.RAFTER,
    "WALLPOST":   AssemblyCategory.WALLPOST,
    "BRACE_VER":  AssemblyCategory.BRACE,
    "BRACE_HOR":  AssemblyCategory.BRACE,
    "PLATE_GIRDER": AssemblyCategory.PLATE_GIRDER,
    "JOIST":      AssemblyCategory.JOIST,
    "STRUT":      AssemblyCategory.STRUT,
    "BRACE":      AssemblyCategory.BRACE,
}


# Mark format per category — {prefix}/{zero-padded number}
PART_MARK_FORMAT: Dict[PartCategory, str] = {
    PartCategory.WEB_PLATE:    "WB/{n}",
    PartCategory.FP_PLATE:     "FP/{n}",
    PartCategory.BASE_PLATE:   "BP/{n}",
    PartCategory.FLANGE_PLATE: "FG/{n}",
    PartCategory.STIFFENERS:   "ST/{n}",
    PartCategory.RIB:          "RB/{n}",
    PartCategory.GUSSET_PLATE: "GP/{n}",
    PartCategory.COVER_PLATE:  "CPL/{n}",
    PartCategory.SPACER:       "SPC/{n}",
    PartCategory.OTHER:        "NU/{n}",
    PartCategory.UNKNOWN:      "NU/{n}",
}


# ----------------------------------------------------------------------
# Result dataclasses
# ----------------------------------------------------------------------
@dataclass
class PartClassification:
    name: str
    prefix: str
    number: int
    category: PartCategory
    mark: str
    is_unknown: bool = False


@dataclass
class AssemblyClassification:
    position: str          # e.g. "PG5/1"
    name: str              # e.g. "PG5/1"
    prefix: str            # longest matched prefix
    number: int
    category: AssemblyCategory
    is_unknown: bool = False


@dataclass
class ClassificationReport:
    """Summary of part classification results for an assembly."""
    assembly_position: str
    total_parts: int
    by_category: Dict[str, int] = field(default_factory=dict)
    unknown_parts: List[str] = field(default_factory=list)
    classifications: List[PartClassification] = field(default_factory=list)


# ----------------------------------------------------------------------
# Classifier
# ----------------------------------------------------------------------
class PartClassifier:
    """Classifies parts and assemblies via longest-prefix matching."""

    def __init__(
        self,
        part_prefixes: Optional[Dict[str, PartCategory]] = None,
        assembly_prefixes: Optional[Dict[str, AssemblyCategory]] = None,
    ) -> None:
        self.part_prefixes = part_prefixes or dict(DEFAULT_PART_PREFIXES)
        self.assembly_prefixes = assembly_prefixes or dict(DEFAULT_ASSEMBLY_PREFIXES)

    # ------------------------------------------------------------------
    # Classify a single part
    # ------------------------------------------------------------------
    def classify_part(self, name: str) -> PartClassification:
        prefix, number = self._split_prefix_number(name)
        category, matched_prefix = self._longest_match(prefix, self.part_prefixes)

        # No match -> UNKNOWN (keep the original prefix for QA reporting)
        if category is None:
            is_unknown = True
            category = PartCategory.UNKNOWN
            matched_prefix = prefix
            log.warning(f"Unknown part prefix: '{prefix}' in part '{name}'")
        else:
            is_unknown = False

        mark = self._build_mark(category, number)
        return PartClassification(
            name=name,
            prefix=matched_prefix,
            number=number,
            category=category,
            mark=mark,
            is_unknown=is_unknown,
        )

    # ------------------------------------------------------------------
    # Classify an assembly
    # ------------------------------------------------------------------
    def classify_assembly(self, position: str) -> AssemblyClassification:
        # Position like "PG5/1" - we want the prefix portion before any digit
        prefix, number = self._split_prefix_number(position)
        category, matched_prefix = self._longest_match(prefix, self.assembly_prefixes)

        # No match -> UNKNOWN (keep the original prefix for QA reporting)
        if category is None:
            is_unknown = True
            category = AssemblyCategory.UNKNOWN
            matched_prefix = prefix
            log.warning(f"Unknown assembly prefix: '{prefix}' in assembly '{position}'")
        else:
            is_unknown = False

        return AssemblyClassification(
            position=position,
            name=position,
            prefix=matched_prefix,
            number=number,
            category=category,
            is_unknown=is_unknown,
        )

    # ------------------------------------------------------------------
    # Batch helpers
    # ------------------------------------------------------------------
    def classify_parts(self, names: List[str]) -> List[PartClassification]:
        return [self.classify_part(n) for n in names]

    def report_for(self, position: str, part_names: List[str]) -> ClassificationReport:
        cls_list = self.classify_parts(part_names)
        by_cat: Dict[str, int] = {}
        unknowns: List[str] = []
        for c in cls_list:
            key = c.category.value
            by_cat[key] = by_cat.get(key, 0) + 1
            if c.is_unknown:
                unknowns.append(c.name)
        return ClassificationReport(
            assembly_position=position,
            total_parts=len(part_names),
            by_category=by_cat,
            unknown_parts=unknowns,
            classifications=cls_list,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    @staticmethod
    def _split_prefix_number(name: str) -> Tuple[str, int]:
        """
        Split 'WB123' -> ('WB', 123)
        Split 'PG5/1' -> ('PG', 5) — only main number, sub-id discarded
        Split 'CPL12' -> ('CPL', 12)
        Split 'XZ'    -> ('XZ', 0)
        """
        if not name:
            return "", 0

        # Strip Tekla sub-position (e.g. "PG5/1" -> "PG5")
        head = name.split("/")[0].strip()

        # Find boundary between alpha and numeric
        idx = 0
        while idx < len(head) and not head[idx].isdigit():
            idx += 1
        prefix = head[:idx]
        rest = head[idx:]
        try:
            number = int(rest) if rest else 0
        except ValueError:
            # If rest has more letters (rare), try to extract leading digits
            digits = ""
            for ch in rest:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            number = int(digits) if digits else 0
        return prefix, number

    @staticmethod
    def _longest_match(
        prefix: str,
        table: Dict[str, "str | Enum"],
    ) -> Tuple["Enum | None", str]:
        """
        Find the longest key in `table` that the given prefix STARTS WITH.
        Returns (category, matched_prefix). If nothing matches, returns (None, "").
        """
        if not prefix:
            return None, ""

        # Sort keys by length DESC so the first match is the longest
        for key in sorted(table.keys(), key=len, reverse=True):
            if prefix.startswith(key):
                return table[key], key
        return None, ""

    @staticmethod
    def _build_mark(category: PartCategory, number: int) -> str:
        fmt = PART_MARK_FORMAT.get(category, "NU/{n}")
        return fmt.format(n=number)


# ----------------------------------------------------------------------
# Module-level singleton
# ----------------------------------------------------------------------
_classifier: Optional[PartClassifier] = None


def get_classifier() -> PartClassifier:
    global _classifier
    if _classifier is None:
        _classifier = PartClassifier()
    return _classifier


__all__ = [
    "PartCategory",
    "AssemblyCategory",
    "PartClassification",
    "AssemblyClassification",
    "ClassificationReport",
    "PartClassifier",
    "get_classifier",
    "DEFAULT_PART_PREFIXES",
    "DEFAULT_ASSEMBLY_PREFIXES",
    "PART_MARK_FORMAT",
]
