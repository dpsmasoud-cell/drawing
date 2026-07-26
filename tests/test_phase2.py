"""
Phase 2 tests - Part Classifier, Assembly Analyzer, Rule Engine.
"""
from __future__ import annotations

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.part_classifier import (
    AssemblyCategory,
    PartCategory,
    PartClassifier,
)
from core.rule_engine import RuleEngine, RuleSet, ViewRule
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection


# ======================================================================
# Part Classifier
# ======================================================================
class TestPartClassifier:
    def setup_method(self) -> None:
        self.clf = PartClassifier()

    def test_classify_wb(self):
        c = self.clf.classify_part("WB123")
        assert c.prefix == "WB"
        assert c.number == 123
        assert c.category == PartCategory.WEB_PLATE
        assert c.mark == "WB/123"
        assert not c.is_unknown

    def test_classify_fp(self):
        c = self.clf.classify_part("FP456")
        assert c.category == PartCategory.FP_PLATE
        assert c.mark == "FP/456"

    def test_classify_cpl_longest_prefix(self):
        """CPL123 must match CPL (COVER_PLATE), not C or CP."""
        c = self.clf.classify_part("CPL123")
        assert c.prefix == "CPL"
        assert c.category == PartCategory.COVER_PLATE
        assert c.mark == "CPL/123"

    def test_classify_st(self):
        c = self.clf.classify_part("ST001")
        assert c.category == PartCategory.STIFFENERS
        assert c.number == 1  # leading zeros stripped by int()

    def test_classify_nu(self):
        c = self.clf.classify_part("NU42")
        assert c.category == PartCategory.OTHER
        assert c.mark == "NU/42"

    def test_classify_unknown_prefix(self):
        c = self.clf.classify_part("XZ123")
        assert c.is_unknown is True
        assert c.category == PartCategory.UNKNOWN
        assert c.prefix == "XZ"

    def test_classify_with_tekla_subposition(self):
        """PG5/1 - prefix is PG, number is 5 (sub-id 1 discarded)."""
        prefix, number = PartClassifier._split_prefix_number("PG5/1")
        assert prefix == "PG"
        assert number == 5

    def test_classify_empty_string(self):
        c = self.clf.classify_part("")
        assert c.prefix == ""
        assert c.number == 0

    def test_classify_only_letters(self):
        c = self.clf.classify_part("WB")
        assert c.prefix == "WB"
        assert c.number == 0

    def test_batch_classify(self):
        names = ["WB1", "FP2", "ST3", "XZ9"]
        results = self.clf.classify_parts(names)
        assert len(results) == 4
        assert results[0].category == PartCategory.WEB_PLATE
        assert results[3].is_unknown

    def test_report_for_groups_by_category(self):
        names = ["WB1", "WB2", "FP1", "FP2", "ST1", "NU1", "XZ1"]
        report = self.clf.report_for("PG5/1", names)
        assert report.total_parts == 7
        assert report.by_category.get("WEB_PLATE") == 2
        assert report.by_category.get("FP_PLATE") == 2
        assert report.by_category.get("STIFFENERS") == 1
        assert report.by_category.get("OTHER") == 1
        assert report.by_category.get("UNKNOWN") == 1
        assert "XZ1" in report.unknown_parts


# ======================================================================
# Assembly Classifier
# ======================================================================
class TestAssemblyClassifier:
    def setup_method(self) -> None:
        self.clf = PartClassifier()

    def test_plate_girder(self):
        c = self.clf.classify_assembly("PG5/1")
        assert c.category == AssemblyCategory.PLATE_GIRDER
        assert c.prefix == "PG"
        assert c.number == 5
        assert not c.is_unknown

    def test_column(self):
        c = self.clf.classify_assembly("CL_12/1")
        assert c.category == AssemblyCategory.COLUMN
        assert c.prefix == "CL_"

    def test_wallpost(self):
        c = self.clf.classify_assembly("WP_22/1")
        assert c.category == AssemblyCategory.WALLPOST

    def test_rafter(self):
        c = self.clf.classify_assembly("RF_8/1")
        assert c.category == AssemblyCategory.RAFTER

    def test_joist(self):
        c = self.clf.classify_assembly("J3/1")
        assert c.category == AssemblyCategory.JOIST

    def test_strut(self):
        c = self.clf.classify_assembly("STR15/1")
        assert c.category == AssemblyCategory.STRUT

    def test_brace_vertical(self):
        c = self.clf.classify_assembly("BRV7/1")
        assert c.category == AssemblyCategory.BRACE

    def test_brace_horizontal(self):
        c = self.clf.classify_assembly("BRH9/1")
        assert c.category == AssemblyCategory.BRACE

    def test_unknown_assembly_prefix(self):
        c = self.clf.classify_assembly("XZ123")
        assert c.is_unknown is True
        assert c.category == AssemblyCategory.UNKNOWN


# ======================================================================
# Assembly Analyzer
# ======================================================================
class TestAssemblyAnalyzer:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_analyze_plate_girder(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        assert snap is not None
        a = self.analyzer.analyze(snap)
        assert a.position == "PG5/1"
        assert a.assembly_type == "PLATE_GIRDER"
        assert a.part_count == 24
        # 3 bolt groups: 7*D18, 9*D29, 3*D29 -> actually 2 unique groups (D29*8.8+D29*10.9 are separate)
        assert a.bolt_count == 19  # 7 + 9 + 3
        assert len(a.bolt_groups) == 3
        assert a.stiffener_count == 8  # ST parts
        assert a.plate_count >= 6  # WB + FP + FG
        assert a.has_unknown_parts is False
        assert a.overall_length_mm == 12000.0
        assert a.main_part is not None
        assert a.main_part["name"] == "WB1"

    def test_analyze_column(self):
        snap = self.adapter.get_assembly_by_position("CL_12/1")
        a = self.analyzer.analyze(snap)
        assert a.assembly_type == "COLUMN"
        assert a.part_count == 7  # main + 2 BP + 4 ST
        assert a.main_part["name"] == "CL_12"
        assert a.stiffener_count == 4

    def test_analyze_unknown_assembly(self):
        snap = self.adapter.get_assembly_by_position("XZ123")
        a = self.analyzer.analyze(snap)
        assert a.assembly_type == "UNKNOWN"
        assert a.has_unknown_parts is True
        assert len(a.part_classification.unknown_parts) == 1

    def test_bolt_groups_aggregation(self):
        """Bolts with same diameter+grade are aggregated."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        a = self.analyzer.analyze(snap)
        # PG5/1 has bolts: 7*D18 8.8, 9*D29 8.8, 3*D29 10.9 -> 3 groups
        diameters = [bg.diameter_mm for bg in a.bolt_groups]
        assert 18.0 in diameters
        assert 29.0 in diameters

    def test_bolt_mark_format(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        a = self.analyzer.analyze(snap)
        marks = [bg.mark for bg in a.bolt_groups]
        assert "7*D18" in marks
        assert "9*D29" in marks
        assert "3*D29" in marks

    def test_parts_summary_lines(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        a = self.analyzer.analyze(snap)
        # Should contain lines like "WB = 2", "FP = 4", etc.
        joined = " ".join(a.parts_summary_lines)
        assert "WB = 2" in joined
        assert "FP = 4" in joined
        assert "ST = 8" in joined

    def test_profile_summary(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        a = self.analyzer.analyze(snap)
        # Plate girder has 2x PL20*1500
        assert "PL20*1500" in a.profile_summary
        assert a.profile_summary["PL20*1500"] == 2

    def test_material_summary(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        a = self.analyzer.analyze(snap)
        # All plate girder parts are S355
        assert "S355" in a.material_summary


# ======================================================================
# Rule Engine
# ======================================================================
class TestRuleEngine:
    def setup_method(self) -> None:
        self.engine = RuleEngine()

    def test_list_profiles_includes_builtins(self):
        profiles = self.engine.list_profiles()
        for expected in ["plate_girder", "column", "rafter", "wallpost", "joist"]:
            assert expected in profiles

    def test_load_plate_girder_profile(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.profile_name == "plate_girder"
        assert rs.assembly_prefix == "PG"
        assert rs.assembly_type == "PLATE_GIRDER"
        assert rs.paper_size == "A3"
        assert rs.scale == "1:20"
        assert "FRONT" in rs.views
        assert "TOP" in rs.views

    def test_view_rules_merged_from_defaults(self):
        rs = self.engine.load_profile("plate_girder")
        # Default FRONT view rule: hidden_lines=False, show_holes=True
        front = rs.get_view_rule("FRONT")
        assert front is not None
        assert front.hidden_lines is False
        assert front.show_holes is True

    def test_view_rules_lookup_case_insensitive(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.get_view_rule("front") is not None
        assert rs.get_view_rule("TOP") is not None
        assert rs.get_view_rule("side") is not None

    def test_dimension_toggles_from_profile(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.has_dimension("overall_length") is True
        assert rs.has_dimension("stiffener_spacing") is True
        # Column profile should have overall_depth = False
        rs_col = self.engine.load_profile("column")
        assert rs_col.has_dimension("overall_depth") is False
        assert rs_col.has_dimension("overall_length") is True

    def test_plate_side_mark_prefixes(self):
        rs = self.engine.load_profile("plate_girder")
        prefixes = rs.plate_side_mark_prefixes()
        assert "FP" in prefixes
        assert "WB" in prefixes
        assert "FG" in prefixes
        # Joist has no plate side marks
        rs_j = self.engine.load_profile("joist")
        assert rs_j.plate_side_mark_prefixes() == []

    def test_section_view_rules_from_profile(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.section_view_rules.enabled is True
        assert rs.section_view_rules.min_stiffeners_for_section == 4

        rs_col = self.engine.load_profile("column")
        assert rs_col.section_view_rules.enabled is False

    def test_detail_view_rules_from_profile(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.detail_view_rules.enabled is True
        assert rs.detail_view_rules.bolt_density_threshold == 6
        assert "supports" in rs.detail_view_rules.preferred_regions

    def test_table_config(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.table["enabled"] is True
        assert "Mark" in rs.table["columns"]
        assert "Profile" in rs.table["columns"]
        assert rs.table["columns"] == ["Mark", "Profile", "No.", "Length"]

    def test_title_block_config(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.title_block["enabled"] is True
        assert "drawing_title" in rs.title_block["fields"]
        assert "scale" in rs.title_block["fields"]

    def test_paper_sizes_from_defaults(self):
        rs = self.engine.load_profile("plate_girder")
        assert "A4" in rs.paper_sizes
        assert "A3" in rs.paper_sizes
        assert rs.paper_sizes["A4"]["width_mm"] == 210

    def test_scale_options_from_defaults(self):
        rs = self.engine.load_profile("plate_girder")
        assert "1:20" in rs.scale_options
        assert "1:5" in rs.scale_options
        assert "1:100" in rs.scale_options

    def test_density_thresholds_from_defaults(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.density_thresholds["low_max"] == 60
        assert rs.density_thresholds["medium_max"] == 80
        assert rs.density_thresholds["high_max"] == 100

    def test_exaggeration_threshold(self):
        rs = self.engine.load_profile("plate_girder")
        assert rs.exaggeration_threshold_mm == 5.0
        assert rs.exaggeration_levels["strong"] == 3.0
        assert rs.exaggeration_levels["medium"] == 6.0

    def test_missing_profile_falls_back_to_defaults(self):
        rs = self.engine.load_profile("does_not_exist")
        assert rs.profile_name == "does_not_exist"
        # Should still have defaults
        assert rs.paper_size == "A4"
        assert "FRONT" in rs.view_rules

    def test_mark_grouping_threshold_default(self):
        rs = self.engine.load_profile("plate_girder")
        # group_threshold comes from default_rules.json -> mark_rules.group_threshold = 3
        # plate_girder profile doesn't override this, so default 3
        assert rs.mark_grouping_threshold() == 3

    def test_ruleset_to_dict_roundtrip(self):
        rs = self.engine.load_profile("plate_girder")
        d = rs.to_dict()
        assert d["profile_name"] == "plate_girder"
        assert d["paper_size"] == "A3"
        assert "FRONT" in d["view_rules"]


# ======================================================================
# Integration: Classifier + Analyzer + Mock
# ======================================================================
class TestIntegration:
    def test_classify_then_analyze_all_mock_assemblies(self):
        """Walk every mock assembly, classify it, and verify analysis."""
        model = MockTeklaModel()
        conn = TeklaConnection()
        conn._model = model
        conn._info.status = conn._info.status.__class__.CONNECTED
        conn._info.is_mock = True
        adapter = TeklaAdapter(conn)
        analyzer = AssemblyAnalyzer()

        snapshots = adapter.list_assemblies()
        assert len(snapshots) >= 5

        for snap in snapshots:
            analysis = analyzer.analyze(snap)
            assert analysis.position == snap.position
            assert analysis.part_count == snap.part_count
            # Each assembly must have at least 1 part
            assert analysis.part_count >= 1
