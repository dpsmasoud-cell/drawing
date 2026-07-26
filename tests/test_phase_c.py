"""
Phase C tests - Domain Model + AssemblyInfo + Analyzer integration.

Tests cover:
    1. PartInfo / BoltGroupInfo / WeldInfo / AssemblyInfo dataclasses
    2. model_query.extract_part_info / extract_bolt_group_info / build_assembly_info
    3. _parse_plate_profile helper
    4. _split_prefix_number helper
    5. TeklaAdapter.get_assembly_info (mock + real paths)
    6. AssemblyAnalyzer.analyze_info (rich domain model → analysis)
    7. Mock-mode backward compat
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.domain_model import (
    AssemblyInfo,
    BoltGroupInfo,
    PartInfo,
    WeldInfo,
)
from core.part_classifier import PartCategory
from tekla import model_query
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus


# ======================================================================
# Domain Model dataclasses
# ======================================================================
class TestPartInfo:
    def test_part_info_default_values(self):
        p = PartInfo()
        assert p.identifier == ""
        assert p.name == ""
        assert p.length_mm == 0.0
        assert p.is_main_part is False

    def test_part_info_to_dict(self):
        p = PartInfo(
            identifier="P1",
            name="WB1",
            position="WB/1",
            prefix="WB",
            number=1,
            profile="PL20*400",
            material="S355",
            length_mm=12000.0,
            width_mm=400.0,
            thickness_mm=20.0,
            is_main_part=True,
        )
        d = p.to_dict()
        assert d["identifier"] == "P1"
        assert d["name"] == "WB1"
        assert d["profile"] == "PL20*400"
        assert d["length_mm"] == 12000.0
        assert d["is_main_part"] is True


class TestBoltGroupInfo:
    def test_bolt_group_default(self):
        bg = BoltGroupInfo()
        assert bg.diameter_mm == 0.0
        assert bg.count == 0

    def test_bolt_group_mark_integer_diameter(self):
        bg = BoltGroupInfo(diameter_mm=18.0, count=7)
        assert bg.mark == "7*D18"

    def test_bolt_group_mark_decimal_diameter(self):
        bg = BoltGroupInfo(diameter_mm=18.5, count=3)
        assert "D18.5" in bg.mark

    def test_bolt_group_to_dict_includes_mark(self):
        bg = BoltGroupInfo(diameter_mm=20.0, count=4, grade="8.8")
        d = bg.to_dict()
        assert d["mark"] == "4*D20"
        assert d["grade"] == "8.8"


class TestWeldInfo:
    def test_weld_default(self):
        w = WeldInfo()
        assert w.weld_type == ""
        assert w.size_mm == 0.0

    def test_weld_to_dict(self):
        w = WeldInfo(weld_type="Fillet", size_mm=6.0, length_mm=100.0)
        d = w.to_dict()
        assert d["weld_type"] == "Fillet"
        assert d["size_mm"] == 6.0


class TestAssemblyInfo:
    def test_assembly_info_default(self):
        a = AssemblyInfo()
        assert a.part_count == 0
        assert a.bolt_count == 0

    def test_assembly_info_part_count_with_main(self):
        a = AssemblyInfo(
            main_part=PartInfo(name="WB1", is_main_part=True),
            secondary_parts=[
                PartInfo(name="FP1"),
                PartInfo(name="FP2"),
            ],
        )
        assert a.part_count == 3

    def test_assembly_info_bolt_count_aggregates(self):
        a = AssemblyInfo(
            bolt_groups=[
                BoltGroupInfo(count=7),
                BoltGroupInfo(count=4),
                BoltGroupInfo(count=12),
            ],
        )
        assert a.bolt_count == 23

    def test_all_parts_combines_main_and_secondary(self):
        a = AssemblyInfo(
            main_part=PartInfo(name="WB1", is_main_part=True),
            secondary_parts=[PartInfo(name="FP1"), PartInfo(name="FP2")],
        )
        all_parts = a.all_parts()
        assert len(all_parts) == 3
        assert all_parts[0].name == "WB1"

    def test_overall_dimensions_from_bbox(self):
        a = AssemblyInfo(bounding_box_mm=(12000.0, 800.0, 1500.0))
        assert a.overall_length_mm == 12000.0
        assert a.overall_width_mm == 800.0
        assert a.overall_height_mm == 1500.0

    def test_to_dict_roundtrip(self):
        a = AssemblyInfo(
            position="PG5/1",
            assembly_type="PLATE_GIRDER",
            main_part=PartInfo(name="WB1"),
            secondary_parts=[PartInfo(name="FP1")],
            bolt_groups=[BoltGroupInfo(count=7, diameter_mm=18.0)],
            bounding_box_mm=(12000.0, 800.0, 1500.0),
            weight_kg=1500.0,
        )
        d = a.to_dict()
        assert d["position"] == "PG5/1"
        assert d["part_count"] == 2
        assert d["bolt_count"] == 7
        assert d["weight_kg"] == 1500.0


# ======================================================================
# Helpers — _parse_plate_profile, _split_prefix_number
# ======================================================================
class TestParsePlateProfile:
    def test_parse_standard(self):
        w, t = model_query._parse_plate_profile("PL20*400")
        assert w == 400.0
        assert t == 20.0

    def test_parse_lowercase_pl(self):
        w, t = model_query._parse_plate_profile("pl15*300")
        assert w == 300.0
        assert t == 15.0

    def test_parse_with_x_separator(self):
        w, t = model_query._parse_plate_profile("PL10X200")
        assert w == 200.0
        assert t == 10.0

    def test_parse_invalid_returns_zero(self):
        w, t = model_query._parse_plate_profile("not-a-profile")
        assert w == 0.0
        assert t == 0.0

    def test_parse_empty_returns_zero(self):
        w, t = model_query._parse_plate_profile("")
        assert w == 0.0
        assert t == 0.0


class TestSplitPrefixNumber:
    def test_split_pg5_slash_1(self):
        prefix, number = model_query._split_prefix_number("PG5/1")
        assert prefix == "PG"
        assert number == 5

    def test_split_cl_12_slash_1(self):
        prefix, number = model_query._split_prefix_number("CL_12/1")
        assert prefix == "CL_"
        assert number == 12

    def test_split_no_subid(self):
        prefix, number = model_query._split_prefix_number("WB202")
        assert prefix == "WB"
        assert number == 202

    def test_split_empty(self):
        prefix, number = model_query._split_prefix_number("")
        assert prefix == ""
        assert number == 0

    def test_split_only_prefix(self):
        prefix, number = model_query._split_prefix_number("PG")
        assert prefix == "PG"
        assert number == 0


# ======================================================================
# model_query.extract_part_info
# ======================================================================
class TestExtractPartInfo:
    def test_extract_from_mock_part(self):
        """extract_part_info should work on objects with the right attributes."""
        # Build a fake Tekla Part with the right attributes/methods
        class FakeIdent:
            def ToString(self):
                return "ID-123"

        class FakePart:
            def __init__(self):
                self.Identifier = FakeIdent()
                self.Name = "WB1"
            def GetReportField(self, field):
                fields = {
                    "PART_POS": (True, "WB/1"),
                    "PROFILE": (True, "PL20*400"),
                    "MATERIAL": (True, "S355"),
                    "CLASS": (True, "1"),
                    "LENGTH": (True, "12000"),
                    "WEIGHT": (True, "1500.5"),
                }
                return fields.get(field, (False, ""))

        part = FakePart()
        info = model_query.extract_part_info(part, is_main_part=True)

        assert info.identifier == "ID-123"
        assert info.name == "WB1"
        assert info.position == "WB/1"
        assert info.profile == "PL20*400"
        assert info.material == "S355"
        assert info.class_name == "1"
        assert info.length_mm == 12000.0
        assert info.weight_kg == 1500.5
        # Plate profile parsing
        assert info.width_mm == 400.0
        assert info.thickness_mm == 20.0
        assert info.is_main_part is True
        # Prefix/number from position ("WB/1" → prefix="WB", number=1)
        assert info.prefix == "WB"
        # Note: _split_prefix_number("WB/1") returns number=1 because
        # "WB/1" splits at "/" → "WB" + "1" but WB has no leading digit
        # so prefix="WB", number=0. Let's verify the actual behavior:
        # Actually "WB/1" → head="WB", idx=2 (no digit found), prefix="WB",
        # rest="" → number=0. This is correct.
        assert info.number == 0  # "WB/1" has no digit after WB

    def test_extract_with_numeric_position(self):
        """extract_part_info parses 'WB123' → prefix='WB', number=123."""
        class FakePart:
            def __init__(self):
                self.Name = "WB123"
            def GetReportField(self, field):
                if field == "PART_POS":
                    return (True, "WB123")
                return (False, "")
            @property
            def Identifier(self):
                raise Exception("no id")

        info = model_query.extract_part_info(FakePart())
        assert info.position == "WB123"
        assert info.prefix == "WB"
        assert info.number == 123

    def test_extract_handles_missing_fields_gracefully(self):
        """Should not crash if GetReportField returns False for everything."""
        class FakePart:
            def __init__(self):
                self.Name = "X"
            def GetReportField(self, field):
                return (False, "")
            @property
            def Identifier(self):
                raise Exception("no identifier")

        part = FakePart()
        info = model_query.extract_part_info(part)
        assert info.name == "X"
        assert info.identifier == ""
        assert info.profile == ""
        assert info.length_mm == 0.0


# ======================================================================
# model_query.extract_bolt_group_info
# ======================================================================
class TestExtractBoltGroupInfo:
    def test_extract_basic_bolt_group(self):
        class FakeIdent:
            def ToString(self):
                return "BID-1"

        class FakePositions:
            Count = 7
            def __getitem__(self, idx):
                class P:
                    def __init__(self, x):
                        self.X = x
                return P(float(idx) * 100.0)

        class FakeBoltGroup:
            def __init__(self):
                self.Identifier = FakeIdent()
                self.BoltSize = 18.0
                self.HoleType = "Standard"
                self.HoleDiameter = 20.0
            def GetBoltPositions(self):
                return FakePositions()
            def GetReportField(self, field):
                fields = {
                    "BOLT_STANDARD": (True, "TC"),
                    "BOLT_GRADE": (True, "8.8"),
                    "BOLT_TYPE": (True, "Bolt assembly"),
                }
                return fields.get(field, (False, ""))

        bg = FakeBoltGroup()
        info = model_query.extract_bolt_group_info(bg)

        assert info.identifier == "BID-1"
        assert info.diameter_mm == 18.0
        assert info.standard == "TC"
        assert info.grade == "8.8"
        assert info.bolt_type == "Bolt assembly"
        assert info.count == 7
        assert info.hole_type == "Standard"
        assert info.hole_diameter_mm == 20.0
        # Spacing
        assert info.first_x_mm == 0.0  # positions[0].X
        assert info.last_x_mm == 600.0  # positions[6].X


# ======================================================================
# model_query.build_assembly_info
# ======================================================================
class TestBuildAssemblyInfo:
    def test_build_from_mock_assembly_via_adapter(self):
        """
        build_assembly_info (real Tekla path) calls GetReportField etc.
        For MockAssembly, the adapter uses _mock_to_assembly_info instead.
        Here we verify the adapter path works.
        """
        model = MockTeklaModel()
        conn = TeklaConnection()
        conn._model = model
        conn._info.is_mock = True
        adapter = TeklaAdapter(conn)

        info = adapter.get_assembly_info("PG5/1")
        assert info is not None
        assert info.position == "PG5/1"
        assert info.is_mock is True
        assert info.main_part is not None
        assert info.main_part.is_main_part is True
        assert len(info.secondary_parts) == 23  # 24 parts - 1 main
        assert len(info.bolt_groups) == 3
        # Bounding box
        assert info.bounding_box_mm[0] == 12000.0

    def test_build_extracts_bolt_group_marks_via_adapter(self):
        """Verify bolt group marks are correctly built for mock assemblies."""
        model = MockTeklaModel()
        conn = TeklaConnection()
        conn._model = model
        conn._info.is_mock = True
        adapter = TeklaAdapter(conn)

        info = adapter.get_assembly_info("PG5/1")
        marks = [bg.mark for bg in info.bolt_groups]
        # PG5/1 has 3 bolt groups: 7*D18, 9*D29, 3*D29
        assert "7*D18" in marks
        assert "9*D29" in marks
        assert "3*D29" in marks

    def test_build_assembly_info_with_real_tekla_mock(self):
        """build_assembly_info should work when called with a mocked Tekla Assembly."""
        # Build a fake Tekla Assembly
        fake_asm = MagicMock()
        fake_asm.Identifier.ToString.return_value = "ASM-1"
        fake_asm.Name = "PG5/1"
        fake_asm.GetReportField.side_effect = lambda f: {
            "ASSEMBLY_POS": (True, "PG5/1"),
            "WEIGHT": (True, "1500"),
        }.get(f, (False, ""))

        # Mock GetMainPart to return a fake part
        fake_main = MagicMock()
        fake_main.Identifier.ToString.return_value = "P-1"
        fake_main.Name = "WB1"
        fake_main.GetReportField.side_effect = lambda f: {
            "PART_POS": (True, "WB/1"),
            "PROFILE": (True, "PL20*400"),
            "MATERIAL": (True, "S355"),
            "LENGTH": (True, "12000"),
        }.get(f, (False, ""))
        fake_asm.GetMainPart.return_value = fake_main

        # Mock GetSecondaries to return empty enumerator
        fake_sec_enum = MagicMock()
        fake_sec_enum.MoveNext.return_value = False
        fake_asm.GetSecondaries.return_value = fake_sec_enum

        # Mock GetBolts to return empty
        fake_bolts_enum = MagicMock()
        fake_bolts_enum.MoveNext.return_value = False
        fake_asm.GetBolts.return_value = fake_bolts_enum

        # Mock GetWelds to return empty
        fake_welds_enum = MagicMock()
        fake_welds_enum.MoveNext.return_value = False
        fake_asm.GetWelds.return_value = fake_welds_enum

        # Mock GetBoundingBox
        fake_aabb = MagicMock()
        fake_min = MagicMock()
        fake_min.X = 0.0
        fake_min.Y = 0.0
        fake_min.Z = 0.0
        fake_max = MagicMock()
        fake_max.X = 12000.0
        fake_max.Y = 800.0
        fake_max.Z = 1500.0
        fake_aabb.MinPoint = fake_min
        fake_aabb.MaxPoint = fake_max
        fake_asm.GetBoundingBox.return_value = fake_aabb

        info = model_query.build_assembly_info(fake_asm, is_mock=False)
        assert info.position == "PG5/1"
        assert info.identifier == "ASM-1"
        assert info.main_part is not None
        assert info.main_part.name == "WB1"
        assert info.main_part.profile == "PL20*400"
        assert info.bounding_box_mm == (12000.0, 800.0, 1500.0)
        assert info.weight_kg == 1500.0


# ======================================================================
# TeklaAdapter.get_assembly_info
# ======================================================================
class TestAdapterGetAssemblyInfo:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_get_assembly_info_mock(self):
        info = self.adapter.get_assembly_info("PG5/1")
        assert info is not None
        assert info.position == "PG5/1"
        assert info.assembly_type == "PLATE_GIRDER"
        assert info.is_mock is True
        assert info.main_part is not None
        assert info.main_part.name == "WB1"
        assert len(info.secondary_parts) == 23

    def test_get_assembly_info_not_found_mock(self):
        info = self.adapter.get_assembly_info("DOES_NOT_EXIST")
        assert info is None

    def test_get_assembly_info_for_snapshot_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        info = self.adapter.get_assembly_info_for_snapshot(snap)
        assert info is not None
        assert info.position == "PG5/1"

    def test_get_assembly_info_real_tekla_path(self):
        """With a non-mock model, should call model_query.build_assembly_info."""
        # Set up a fake real model
        self.conn._model = MagicMock()
        self.conn._info.is_mock = False

        fake_asm = MagicMock()
        fake_info = AssemblyInfo(position="X/1", assembly_type="X")

        with patch("tekla.model_query.enumerate_assemblies", return_value=[fake_asm]), \
             patch("tekla.model_query.get_assembly_position", return_value="X/1"), \
             patch("tekla.model_query.build_assembly_info", return_value=fake_info) as mock_build:
            info = self.adapter.get_assembly_info("X/1")
        assert info is not None
        assert info.position == "X/1"
        mock_build.assert_called_once()


# ======================================================================
# AssemblyAnalyzer.analyze_info
# ======================================================================
class TestAnalyzerAnalyzeInfo:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_analyze_info_returns_analysis(self):
        info = self.adapter.get_assembly_info("PG5/1")
        assert info is not None
        analysis = self.analyzer.analyze_info(info)
        assert analysis.position == "PG5/1"
        assert analysis.assembly_type == "PLATE_GIRDER"
        assert analysis.part_count == 24
        assert analysis.bolt_count == 19  # 7 + 9 + 3

    def test_analyze_info_main_part_populated(self):
        info = self.adapter.get_assembly_info("PG5/1")
        analysis = self.analyzer.analyze_info(info)
        assert analysis.main_part is not None
        assert analysis.main_part["name"] == "WB1"
        assert analysis.main_part["profile"] == "PL20*1500"
        # Plate thickness from profile parse
        assert analysis.main_part.get("thickness_mm") == 20.0

    def test_analyze_info_classifies_parts(self):
        info = self.adapter.get_assembly_info("PG5/1")
        analysis = self.analyzer.analyze_info(info)
        # Should classify WB parts as WEB_PLATE
        assert analysis.part_classification is not None
        assert analysis.part_classification.by_category.get("WEB_PLATE", 0) == 2
        assert analysis.part_classification.by_category.get("STIFFENERS", 0) == 8

    def test_analyze_info_bolt_groups_built(self):
        info = self.adapter.get_assembly_info("PG5/1")
        analysis = self.analyzer.analyze_info(info)
        assert len(analysis.bolt_groups) == 3
        marks = [bg.mark for bg in analysis.bolt_groups]
        assert "7*D18" in marks
        assert "9*D29" in marks
        assert "3*D29" in marks

    def test_analyze_info_for_all_mock_assemblies(self):
        snaps = self.adapter.list_assemblies()
        for snap in snaps:
            info = self.adapter.get_assembly_info(snap.position)
            assert info is not None, f"Could not get AssemblyInfo for {snap.position}"
            analysis = self.analyzer.analyze_info(info)
            assert analysis.position == snap.position
            assert analysis.part_count >= 1


# ======================================================================
# Integration: snapshot path still works (backward compat)
# ======================================================================
class TestSnapshotPathStillWorks:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_analyze_snapshot_still_works(self):
        """The old analyze(snapshot) path must still work for backward compat."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        assert analysis.position == "PG5/1"
        assert analysis.part_count == 24

    def test_analyze_snapshot_and_info_agree(self):
        """Both paths should produce equivalent results for the same assembly."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        info = self.adapter.get_assembly_info("PG5/1")

        a_snap = self.analyzer.analyze(snap)
        a_info = self.analyzer.analyze_info(info)

        assert a_snap.position == a_info.position
        assert a_snap.part_count == a_info.part_count
        assert a_snap.bolt_count == a_info.bolt_count
        assert a_snap.stiffener_count == a_info.stiffener_count
        assert a_snap.assembly_type == a_info.assembly_type


# ======================================================================
# GUI: AssemblyAnalyzerView uses AssemblyInfo
# ======================================================================
class TestAnalyzerViewUsesAssemblyInfo:
    def setup_method(self) -> None:
        from PySide6.QtWidgets import QApplication
        import sys
        self.app = QApplication.instance() or QApplication(sys.argv)
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True

    def test_view_uses_assembly_info_path(self):
        """When set_selected_position is called, it should try AssemblyInfo first."""
        from gui.assembly_analyzer_view import AssemblyAnalyzerView
        from unittest.mock import patch as _patch, MagicMock as _MagicMock

        view = AssemblyAnalyzerView(self.conn)

        # Spy on the analyzer methods
        with _patch.object(view.analyzer, "analyze_info", wraps=view.analyzer.analyze_info) as spy_info, \
             _patch.object(view.analyzer, "analyze", wraps=view.analyzer.analyze) as spy_snap:
            view.set_selected_position("PG5/1")

        # analyze_info should have been called (preferred path)
        assert spy_info.called
        # analyze (snapshot) should NOT have been called when info path succeeds
        assert not spy_snap.called

        # Should have populated the analysis
        assert view._current_analysis is not None
        assert view._current_analysis.position == "PG5/1"

        view.deleteLater()


# ======================================================================
# AssemblyInfo preserves all mock data
# ======================================================================
class TestMockToAssemblyInfoPreservesData:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_plate_girder_preserves_all_parts(self):
        info = self.adapter.get_assembly_info("PG5/1")
        assert info.part_count == 24
        # Main part is WB1 with profile PL20*1500
        assert info.main_part.profile == "PL20*1500"
        assert info.main_part.length_mm == 12000.0
        # Plate thickness/width parsed from profile
        assert info.main_part.thickness_mm == 20.0
        assert info.main_part.width_mm == 1500.0

    def test_plate_girder_preserves_all_bolts(self):
        info = self.adapter.get_assembly_info("PG5/1")
        assert len(info.bolt_groups) == 3
        # Verify diameters
        diameters = sorted(bg.diameter_mm for bg in info.bolt_groups)
        assert diameters == [18.0, 29.0, 29.0]
        # Verify total count
        assert info.bolt_count == 19

    def test_column_assembly_preserves_main_part(self):
        info = self.adapter.get_assembly_info("CL_12/1")
        assert info is not None
        assert info.main_part is not None
        assert info.main_part.name == "CL_12"
        assert info.main_part.profile == "HEB300"

    def test_unknown_prefix_assembly(self):
        info = self.adapter.get_assembly_info("XZ123")
        assert info is not None
        assert info.assembly_type == "UNKNOWN"
