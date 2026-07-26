"""
Domain Model for Tekla assemblies.

Pure-Python dataclasses that capture all the information extracted from
the Tekla Open API. Core engines consume these — they never touch
Tekla types directly.

The model is split into:
    - PartInfo        : single part (main or secondary)
    - BoltGroupInfo   : single bolt group
    - WeldInfo        : single weld
    - AssemblyInfo    : full assembly with all sub-objects

The TeklaAdapter builds these from real Tekla objects (via model_query);
the MockAdapter builds them from its seed data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Tuple


@dataclass
class PartInfo:
    """A single part (main or secondary) of an assembly."""
    identifier: str = ""
    name: str = ""
    position: str = ""           # e.g. "WB/1" — part position
    prefix: str = ""             # parsed prefix, e.g. "WB"
    number: int = 0              # parsed number
    profile: str = ""
    material: str = ""
    class_name: str = ""         # Tekla "class" field (1, 2, 7, ...)
    length_mm: float = 0.0
    width_mm: float = 0.0        # for plates: width; for sections: 0
    thickness_mm: float = 0.0    # for plates: thickness; for sections: 0
    height_mm: float = 0.0       # for sections: height; for plates: 0
    weight_kg: float = 0.0
    is_main_part: bool = False
    raw: Any = None              # underlying Tekla Part object (None in mock)

    def to_dict(self) -> dict:
        return {
            "identifier": self.identifier,
            "name": self.name,
            "position": self.position,
            "prefix": self.prefix,
            "number": self.number,
            "profile": self.profile,
            "material": self.material,
            "class_name": self.class_name,
            "length_mm": self.length_mm,
            "width_mm": self.width_mm,
            "thickness_mm": self.thickness_mm,
            "height_mm": self.height_mm,
            "weight_kg": self.weight_kg,
            "is_main_part": self.is_main_part,
        }


@dataclass
class BoltGroupInfo:
    """A single bolt group."""
    identifier: str = ""
    diameter_mm: float = 0.0
    standard: str = ""           # e.g. "TC" or "A325"
    grade: str = ""              # e.g. "8.8" or "10.9"
    bolt_type: str = ""          # e.g. "Bolt assembly" / "Site bolt"
    count: int = 0
    hole_type: str = ""          # e.g. "Standard" / "Oversized"
    hole_diameter_mm: float = 0.0
    # Spacing info (first/last bolt position relative to part start)
    first_x_mm: float = 0.0
    last_x_mm: float = 0.0
    raw: Any = None

    @property
    def mark(self) -> str:
        """Bolt mark like '7*D18'."""
        d = int(self.diameter_mm) if self.diameter_mm == int(self.diameter_mm) else self.diameter_mm
        return f"{self.count}*D{d}"

    def to_dict(self) -> dict:
        return {
            "identifier": self.identifier,
            "diameter_mm": self.diameter_mm,
            "standard": self.standard,
            "grade": self.grade,
            "bolt_type": self.bolt_type,
            "count": self.count,
            "hole_type": self.hole_type,
            "hole_diameter_mm": self.hole_diameter_mm,
            "first_x_mm": self.first_x_mm,
            "last_x_mm": self.last_x_mm,
            "mark": self.mark,
        }


@dataclass
class WeldInfo:
    """A single weld."""
    identifier: str = ""
    weld_type: str = ""          # "Fillet", "Butt", "Plug", ...
    size_mm: float = 0.0
    length_mm: float = 0.0
    throat_mm: float = 0.0       # for fillet welds
    standard: str = ""
    raw: Any = None

    def to_dict(self) -> dict:
        return {
            "identifier": self.identifier,
            "weld_type": self.weld_type,
            "size_mm": self.size_mm,
            "length_mm": self.length_mm,
            "throat_mm": self.throat_mm,
            "standard": self.standard,
        }


@dataclass
class AssemblyInfo:
    """Full assembly with all sub-objects (parts, bolts, welds)."""
    identifier: str = ""
    position: str = ""           # e.g. "PG5/1"
    name: str = ""
    prefix: str = ""
    number: int = 0
    assembly_type: str = ""      # from classifier
    main_part: Optional[PartInfo] = None
    secondary_parts: List[PartInfo] = field(default_factory=list)
    bolt_groups: List[BoltGroupInfo] = field(default_factory=list)
    welds: List[WeldInfo] = field(default_factory=list)
    bounding_box_mm: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    weight_kg: float = 0.0
    is_mock: bool = False
    raw: Any = None

    @property
    def part_count(self) -> int:
        n = 1 if self.main_part else 0
        return n + len(self.secondary_parts)

    @property
    def bolt_count(self) -> int:
        return sum(bg.count for bg in self.bolt_groups)

    @property
    def overall_length_mm(self) -> float:
        return self.bounding_box_mm[0]

    @property
    def overall_width_mm(self) -> float:
        return self.bounding_box_mm[1]

    @property
    def overall_height_mm(self) -> float:
        return self.bounding_box_mm[2]

    def all_parts(self) -> List[PartInfo]:
        """Return main + secondary parts as a single list."""
        parts: List[PartInfo] = []
        if self.main_part:
            parts.append(self.main_part)
        parts.extend(self.secondary_parts)
        return parts

    def to_dict(self) -> dict:
        return {
            "identifier": self.identifier,
            "position": self.position,
            "name": self.name,
            "prefix": self.prefix,
            "number": self.number,
            "assembly_type": self.assembly_type,
            "main_part": self.main_part.to_dict() if self.main_part else None,
            "secondary_parts": [p.to_dict() for p in self.secondary_parts],
            "bolt_groups": [b.to_dict() for b in self.bolt_groups],
            "welds": [w.to_dict() for w in self.welds],
            "bounding_box_mm": list(self.bounding_box_mm),
            "weight_kg": self.weight_kg,
            "is_mock": self.is_mock,
            "part_count": self.part_count,
            "bolt_count": self.bolt_count,
        }


__all__ = [
    "PartInfo",
    "BoltGroupInfo",
    "WeldInfo",
    "AssemblyInfo",
]
