"""
Mock Tekla Adapter.

Provides fake-but-realistic data so the GUI, rule engine, classifier,
drawing planner and tests can run WITHOUT a live Tekla Structures install.

When Tekla Open API is available at runtime, the real `Tekla.Structures.Model`
and `Tekla.Structures.Drawing` namespaces are used instead.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, List

from core.logger import get_logger

log = get_logger("tekla.mock")


# ----------------------------------------------------------------------
# Mock data structures (mirror the subset of Tekla Open API we use)
# ----------------------------------------------------------------------
@dataclass
class MockPart:
    identifier: str
    name: str
    prefix: str
    number: int
    profile: str
    material: str
    length_mm: float
    width_mm: float = 0.0
    height_mm: float = 0.0
    class_name: str = "PART"
    is_main_part: bool = False


@dataclass
class MockBolt:
    identifier: str
    diameter_mm: float
    count: int
    grade: str = "8.8"
    bolt_type: str = "BOLT assembly"


@dataclass
class MockAssembly:
    identifier: str
    prefix: str
    number: int
    name: str  # full Tekla assembly position, e.g. "PG5/1"
    parts: List[MockPart] = field(default_factory=list)
    bolts: List[MockBolt] = field(default_factory=list)
    bounding_box_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)

    @property
    def position(self) -> str:
        """Full Tekla assembly position string, e.g. 'PG5/1'."""
        return self.name

    @property
    def assembly_type(self) -> str:
        return _infer_assembly_type(self.prefix)


def _infer_assembly_type(prefix: str) -> str:
    table = {
        "CL_": "COLUMN",
        "WP_": "WALLPOST",
        "RF_": "RAFTER",
        "PG": "PLATE_GIRDER",
        "J": "JOIST",
        "STR": "STRUT",
        "BRV": "BRACE",
        "BRH": "BRACE",
    }
    for p, t in table.items():
        if prefix.startswith(p):
            return t
    return "UNKNOWN"


class MockTeklaModel:
    """Drop-in replacement for `Tekla.Structures.Model.Model`."""

    def __init__(self) -> None:
        self._assemblies: list[MockAssembly] = self._seed_assemblies()
        self._selected_ids: set[str] = set()

    # -- API surface used by the app --------------------------------
    def GetConnectionStatus(self) -> bool:
        return True

    def GetInfo(self) -> Any:
        return _MockModelInfo()

    # -- Assembly enumeration ---------------------------------------
    def get_assemblies(self) -> list[MockAssembly]:
        return list(self._assemblies)

    def get_assembly_by_position(self, position: str) -> MockAssembly | None:
        for asm in self._assemblies:
            if asm.position == position:
                return asm
        return None

    # -- Selection mirroring ---------------------------------------
    def get_selected_assemblies(self) -> list[MockAssembly]:
        return [a for a in self._assemblies if a.identifier in self._selected_ids]

    def set_selection(self, identifiers: list[str]) -> None:
        self._selected_ids = set(identifiers)

    # -- Seed data -------------------------------------------------
    def _seed_assemblies(self) -> list[MockAssembly]:
        random.seed(42)
        assemblies: list[MockAssembly] = []

        # Plate Girder PG5/1
        assemblies.append(
            MockAssembly(
                identifier="asm-001",
                prefix="PG",
                number=5,
                name="PG5/1",
                parts=self._make_plate_girder_parts(),
                bolts=[
                    MockBolt("b1", 18.0, 7, "8.8"),
                    MockBolt("b2", 29.0, 9, "8.8"),
                    MockBolt("b3", 29.0, 3, "10.9"),
                ],
                bounding_box_mm=(12000.0, 800.0, 1500.0),
            )
        )

        # Column CL_12
        assemblies.append(
            MockAssembly(
                identifier="asm-002",
                prefix="CL_",
                number=12,
                name="CL_12/1",
                parts=self._make_column_parts(),
                bolts=[
                    MockBolt("b1", 20.0, 4, "8.8"),
                    MockBolt("b2", 24.0, 6, "8.8"),
                ],
                bounding_box_mm=(4500.0, 350.0, 350.0),
            )
        )

        # Rafter RF_8
        assemblies.append(
            MockAssembly(
                identifier="asm-003",
                prefix="RF_",
                number=8,
                name="RF_8/1",
                parts=self._make_rafter_parts(),
                bolts=[
                    MockBolt("b1", 22.0, 8, "8.8"),
                    MockBolt("b2", 22.0, 4, "10.9"),
                ],
                bounding_box_mm=(9000.0, 600.0, 900.0),
            )
        )

        # Wallpost WP_22
        assemblies.append(
            MockAssembly(
                identifier="asm-004",
                prefix="WP_",
                number=22,
                name="WP_22/1",
                parts=self._make_wallpost_parts(),
                bolts=[MockBolt("b1", 16.0, 4, "8.8")],
                bounding_box_mm=(3600.0, 200.0, 200.0),
            )
        )

        # Joist J3
        assemblies.append(
            MockAssembly(
                identifier="asm-005",
                prefix="J",
                number=3,
                name="J3/1",
                parts=self._make_joist_parts(),
                bolts=[
                    MockBolt("b1", 16.0, 6, "8.8"),
                    MockBolt("b2", 16.0, 6, "8.8"),
                ],
                bounding_box_mm=(6000.0, 200.0, 300.0),
            )
        )

        # Unknown prefix XZ123 (for QA / unknown prefix manager)
        assemblies.append(
            MockAssembly(
                identifier="asm-006",
                prefix="XZ",
                number=123,
                name="XZ123",
                parts=[
                    MockPart("p1", "XZ123", "XZ", 123, "PL10*100", "S355", 500.0),
                ],
                bolts=[],
                bounding_box_mm=(500.0, 100.0, 10.0),
            )
        )

        return assemblies

    def _make_plate_girder_parts(self) -> list[MockPart]:
        parts: list[MockPart] = []
        parts.append(MockPart("p1", "WB1", "WB", 1, "PL20*1500", "S355", 12000.0, 20.0, 1500.0, is_main_part=True))
        parts.append(MockPart("p2", "WB1", "WB", 2, "PL20*1500", "S355", 12000.0, 20.0, 1500.0))
        for i in range(4):
            parts.append(MockPart(f"fp{i+1}", f"FP{i+1}", "FP", 100 + i, "PL20*400", "S355", 12000.0, 400.0, 20.0))
        for i in range(6):
            parts.append(MockPart(f"fg{i+1}", f"FG{i+1}", "FG", 200 + i, "PL15*300", "S355", 600.0, 300.0, 15.0))
        for i in range(8):
            parts.append(MockPart(f"st{i+1}", f"ST{i+1}", "ST", 300 + i, "PL10*200", "S355", 800.0, 200.0, 10.0))
        for i in range(4):
            parts.append(MockPart(f"nu{i+1}", f"NU{i+1}", "NU", 400 + i, "L75*75*8", "S235", 200.0))
        return parts

    def _make_column_parts(self) -> list[MockPart]:
        parts: list[MockPart] = []
        parts.append(MockPart("c1", "CL_12", "CL_", 12, "HEB300", "S355", 4500.0, 300.0, 300.0, is_main_part=True))
        parts.append(MockPart("c2", "BP1", "BP", 1, "PL30*500", "S355", 500.0, 500.0, 30.0))
        parts.append(MockPart("c3", "BP2", "BP", 2, "PL30*500", "S355", 500.0, 500.0, 30.0))
        for i in range(4):
            parts.append(MockPart(f"st{i+1}", f"ST{i+1}", "ST", 500 + i, "PL10*200", "S355", 280.0, 200.0, 10.0))
        return parts

    def _make_rafter_parts(self) -> list[MockPart]:
        parts: list[MockPart] = []
        parts.append(MockPart("r1", "RF_8", "RF_", 8, "IPE400", "S355", 9000.0, 180.0, 400.0, is_main_part=True))
        for i in range(2):
            parts.append(MockPart(f"fp{i+1}", f"FP{i+1}", "FP", 600 + i, "PL15*300", "S355", 9000.0, 300.0, 15.0))
        for i in range(4):
            parts.append(MockPart(f"fg{i+1}", f"FG{i+1}", "FG", 700 + i, "PL12*200", "S355", 400.0, 200.0, 12.0))
        for i in range(3):
            parts.append(MockPart(f"st{i+1}", f"ST{i+1}", "ST", 800 + i, "PL8*150", "S355", 350.0, 150.0, 8.0))
        return parts

    def _make_wallpost_parts(self) -> list[MockPart]:
        parts: list[MockPart] = []
        parts.append(MockPart("w1", "WP_22", "WP_", 22, "IPE200", "S235", 3600.0, 100.0, 200.0, is_main_part=True))
        parts.append(MockPart("w2", "BP1", "BP", 1, "PL20*300", "S235", 300.0, 300.0, 20.0))
        for i in range(2):
            parts.append(MockPart(f"st{i+1}", f"ST{i+1}", "ST", 900 + i, "PL6*120", "S235", 180.0, 120.0, 6.0))
        return parts

    def _make_joist_parts(self) -> list[MockPart]:
        parts: list[MockPart] = []
        parts.append(MockPart("j1", "J3", "J", 3, "UPN200", "S235", 6000.0, 200.0, 80.0, is_main_part=True))
        parts.append(MockPart("j2", "J3", "J", 4, "UPN200", "S235", 6000.0, 200.0, 80.0))
        for i in range(5):
            parts.append(MockPart(f"st{i+1}", f"ST{i+1}", "ST", 910 + i, "PL6*150", "S235", 180.0, 150.0, 6.0))
        return parts


@dataclass
class _MockModelInfo:
    ModelPath: str = "<mock-model>"


__all__ = [
    "MockTeklaModel",
    "MockAssembly",
    "MockPart",
    "MockBolt",
]
