"""
Phase 5 tests - Mark Generator, Mark Grouping, Mark Placement,
Bolt Mark Generator, Hole Dimension Engine.
"""
from __future__ import annotations

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.bolt_mark_generator import (
    BOLT_FORMAT_COUNT_DIAMETER,
    BOLT_FORMAT_COUNT_DIAMETER_GRADE,
    BOLT_FORMAT_FULL,
    BoltMarkGenerator,
    BoltMarkReport,
)
from core.dimension_engine import DimensionCategory, DimensionEngine
from core.dimension_exaggeration import ExaggerationEngine
from core.drawing_builder import DrawingBuilder, DrawingBuildResult
from core.drawing_planner import DrawingPlanner, MarkPlan
from core.hole_dimension_engine import HoleDimensionEngine, HoleDimensionReport
from core.mark_generator import MarkGenerator, MarkGenerationReport, PlannedPartMark
from core.mark_grouping import (
    GROUP_FORMAT_PAREN,
    GROUP_FORMAT_TYP,
    MarkGroupingEngine,
    MarkGroupingReport,
)
from core.mark_placement import MarkPlacementEngine, MarkPlacementReport
from core.part_classifier import PartCategory
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection


# ----------------------------------------------------------------------
# Shared fixture
# ----------------------------------------------------------------------
@pytest.fixture
def mock_setup():
    model = MockTeklaModel()
    conn = TeklaConnection()
    conn._model = model
    conn._info.status = conn._info.status.__class__.CONNECTED
    conn._info.is_mock = True
    return model, TeklaAdapter(conn), AssemblyAnalyzer(), DrawingPlanner()


# ======================================================================
# Mark Generator
# ======================================================================
class TestMarkGenerator:
    def test_generates_marks_for_plate_girder(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = MarkGenerator()
        report = gen.generate(analysis, plan.marks)
        assert isinstance(report, MarkGenerationReport)
        # Plate girder has 24 parts
        assert len(report.marks) == 24
        # All marks have non-empty mark text
        for m in report.marks:
            assert m.mark != ""
            assert m.group_key != ""

    def test_mark_text_uses_classifier_format(self, mock_setup):
        """Mark text should be like 'WB/1', 'FP/101', etc."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = MarkGenerator()
        report = gen.generate(analysis, plan.marks)
        # Find a WB part
        wb_marks = [m for m in report.marks if m.part_prefix == "WB"]
        assert len(wb_marks) >= 1
        for m in wb_marks:
            assert m.mark.startswith("WB/")
            assert m.category == PartCategory.WEB_PLATE

    def test_group_key_includes_profile_length_material(self, mock_setup):
        """Two parts with same prefix+profile+length+material share a group_key."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = MarkGenerator()
        report = gen.generate(analysis, plan.marks)
        # Plate girder has 2 WB parts with same profile+length+material
        wb_marks = [m for m in report.marks if m.part_prefix == "WB"]
        if len(wb_marks) >= 2:
            assert wb_marks[0].group_key == wb_marks[1].group_key

    def test_disabled_part_marks_returns_empty(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        plan.marks.part_marks = False  # disable
        gen = MarkGenerator()
        report = gen.generate(analysis, plan.marks)
        assert len(report.marks) == 0
        assert any("disabled" in n for n in report.notes)

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = MarkGenerator()
        report = gen.generate(analysis, plan.marks)
        d = report.to_dict()
        assert "marks" in d
        assert "skipped_count" in d


# ======================================================================
# Mark Grouping Engine
# ======================================================================
class TestMarkGroupingEngine:
    def _make_mark(self, prefix: str, number: int, profile: str = "P1", length: float = 100.0):
        return PlannedPartMark(
            part_name=f"{prefix}{number}",
            part_prefix=prefix,
            category=PartCategory.STIFFENERS,
            mark=f"{prefix}/{number}",
            number=number,
            group_key=f"{prefix}|{profile}|{int(length)}|S355",
            profile=profile,
            material="S355",
            length_mm=length,
        )

    def test_no_grouping_when_disabled(self):
        marks = [self._make_mark("ST", 1), self._make_mark("ST", 2), self._make_mark("ST", 3)]
        plan = MarkPlan(part_marks=True, grouping=False, group_threshold=3)
        eng = MarkGroupingEngine()
        report = eng.evaluate(marks, plan)
        assert len(report.groups) == 0
        assert report.standalone_count == 3
        assert report.final_mark_count == 3

    def test_groups_when_threshold_met(self):
        marks = [self._make_mark("ST", 1), self._make_mark("ST", 2), self._make_mark("ST", 3)]
        plan = MarkPlan(part_marks=True, grouping=True, group_threshold=3)
        eng = MarkGroupingEngine()
        report = eng.evaluate(marks, plan)
        assert len(report.groups) == 1
        assert report.groups[0].count == 3
        assert report.grouped_out_count == 2
        assert report.final_mark_count == 1

    def test_does_not_group_below_threshold(self):
        marks = [self._make_mark("ST", 1), self._make_mark("ST", 2)]  # only 2
        plan = MarkPlan(part_marks=True, grouping=True, group_threshold=3)
        eng = MarkGroupingEngine()
        report = eng.evaluate(marks, plan)
        assert len(report.groups) == 0
        assert report.standalone_count == 2

    def test_grouped_marks_marked_as_grouped(self):
        marks = [self._make_mark("ST", i) for i in range(1, 6)]  # 5 marks
        plan = MarkPlan(part_marks=True, grouping=True, group_threshold=3)
        eng = MarkGroupingEngine()
        report = eng.evaluate(marks, plan)
        # First mark should be the representative (not grouped=True)
        # Other 4 should have grouped=True
        grouped_count = sum(1 for m in marks if m.grouped)
        assert grouped_count == 4
        # Representative should have group_count=5
        rep = next(m for m in marks if not m.grouped)
        assert rep.group_count == 5

    def test_format_grouped_mark_typ(self):
        eng = MarkGroupingEngine(group_format=GROUP_FORMAT_TYP)
        result = eng.format_grouped_mark("ST/101", 5)
        assert "TYP. 5" in result

    def test_format_grouped_mark_paren(self):
        eng = MarkGroupingEngine(group_format=GROUP_FORMAT_PAREN)
        result = eng.format_grouped_mark("ST/101", 5)
        assert "(5X)" in result

    def test_format_grouped_mark_count_one_returns_empty_suffix(self):
        eng = MarkGroupingEngine()
        result = eng.format_grouped_mark("ST/101", 1)
        # Should not append suffix for count=1
        assert "TYP" not in result
        assert "(1X)" not in result

    def test_groups_plate_girder_stiffeners(self, mock_setup):
        """PG5/1 has 8 ST parts — should be grouped into 1 representative."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = MarkGenerator()
        mark_report = gen.generate(analysis, plan.marks)
        eng = MarkGroupingEngine()
        report = eng.evaluate(mark_report.marks, plan.marks)
        # Should have at least 1 group (the 8 stiffeners)
        st_groups = [g for g in report.groups if g.representative.part_prefix == "ST"]
        assert len(st_groups) >= 1
        # Verify count
        assert st_groups[0].count >= 3

    def test_to_dict(self):
        marks = [self._make_mark("ST", i) for i in range(1, 4)]
        plan = MarkPlan(part_marks=True, grouping=True, group_threshold=3)
        eng = MarkGroupingEngine()
        report = eng.evaluate(marks, plan)
        d = report.to_dict()
        assert "groups" in d
        assert "standalone_count" in d
        assert "final_mark_count" in d


# ======================================================================
# Mark Placement Engine
# ======================================================================
class TestMarkPlacementEngine:
    def _make_mark(self, name: str, x: float = 0.0, y: float = 0.0):
        return PlannedPartMark(
            part_name=name,
            part_prefix=name[:2],
            category=PartCategory.WEB_PLATE,
            mark=f"{name[:2]}/{name[2:]}",
            number=int(name[2:]) if name[2:].isdigit() else 0,
            group_key=name,
            x_mm=x,
            y_mm=y,
        )

    def test_returns_report(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:50")
        gen = MarkGenerator()
        mark_report = gen.generate(analysis, plan.marks)
        # Need view_specs for placement
        from core.view_manager import ViewManager
        vm = ViewManager()
        view_specs = vm.build_view_specs(
            plan.views, 594.0, 841.0, plan.scale,
            title_block_enabled=True, table_enabled=True,
        )
        eng = MarkPlacementEngine()
        report = eng.evaluate(mark_report.marks, view_specs, plan, 594.0, 841.0)
        assert isinstance(report, MarkPlacementReport)
        # All non-grouped marks should be placed (some may be unresolved)
        assert len(report.placed) >= 1

    def test_skipped_when_mark_is_grouped(self):
        """Grouped-out marks should be skipped."""
        m1 = self._make_mark("WB1")
        m2 = self._make_mark("WB2")
        m2.grouped = True  # mark as grouped-out
        plan = MarkPlan(part_marks=True, grouping=False, group_threshold=3)
        from core.drawing_planner import DrawingPlan
        drawing_plan = DrawingPlan(
            assembly_position="X",
            assembly_name="X",
            assembly_type="X",
            overall_length_mm=1000,
            overall_width_mm=100,
            overall_height_mm=100,
            part_count=2,
            bolt_count=0,
            stiffener_count=0,
            plate_count=0,
            has_unknown_parts=False,
            profile_name="test",
        )
        eng = MarkPlacementEngine()
        report = eng.evaluate([m1, m2], [], drawing_plan, 210.0, 297.0)
        assert len(report.placed) == 1
        assert report.skipped_count == 1
        assert report.placed[0].part_name == "WB1"

    def test_repositioned_when_collision(self):
        """Two marks at the same position should trigger repositioning."""
        # Two marks that will be placed at the same initial anchor (center of view)
        m1 = self._make_mark("WB1")
        m2 = self._make_mark("WB2")
        from core.drawing_planner import DrawingPlan
        from core.view_manager import ViewSpec
        plan = DrawingPlan(
            assembly_position="X", assembly_name="X", assembly_type="X",
            overall_length_mm=1000, overall_width_mm=100, overall_height_mm=100,
            part_count=2, bolt_count=0, stiffener_count=0, plate_count=0,
            has_unknown_parts=False, profile_name="test",
        )
        # Use a single view at (20, 20, 100, 100) — both marks will land at (70, 70)
        view_specs = [ViewSpec(
            name="FRONT", view_kind="main", view_direction="FRONT",
            hidden_lines=False, show_holes=True, show_bolts=True, show_welds=False,
            label="FRONT", x_mm=20.0, y_mm=20.0, width_mm=100.0, height_mm=100.0, scale="1:20",
        )]
        eng = MarkPlacementEngine()
        report = eng.evaluate([m1, m2], view_specs, plan, 210.0, 297.0)
        # Either repositioned or unresolved, but should not be both at the same place
        assert report.repositioned_count + report.unresolved_count >= 1

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:50")
        gen = MarkGenerator()
        mark_report = gen.generate(analysis, plan.marks)
        from core.view_manager import ViewManager
        vm = ViewManager()
        view_specs = vm.build_view_specs(plan.views, 594.0, 841.0, plan.scale, title_block_enabled=True, table_enabled=True)
        eng = MarkPlacementEngine()
        report = eng.evaluate(mark_report.marks, view_specs, plan, 594.0, 841.0)
        d = report.to_dict()
        assert "placed" in d
        assert "skipped_count" in d


# ======================================================================
# Bolt Mark Generator
# ======================================================================
class TestBoltMarkGenerator:
    def test_generates_marks_for_plate_girder(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = BoltMarkGenerator()
        report = gen.generate(analysis, plan.marks)
        assert isinstance(report, BoltMarkReport)
        # PG5/1 has 3 bolt groups: 7*D18, 9*D29, 3*D29
        # All have different (diameter, grade, type) — so 3 unique marks
        assert len(report.marks) == 3
        marks_text = [m.mark for m in report.marks]
        assert "7*D18" in marks_text
        assert "9*D29" in marks_text
        assert "3*D29" in marks_text

    def test_groups_bolt_groups_with_same_diameter_grade_type(self):
        """If two bolt groups share diameter+grade+type, they should be merged."""
        from core.assembly_analyzer import BoltGroupSummary
        from core.assembly_analyzer import AssemblyAnalysis

        # Mock analysis with 2 bolt groups sharing the same diameter+grade+type
        analysis = AssemblyAnalysis(
            position="TEST",
            name="TEST",
            assembly_type="TEST",
            bounding_box_mm=(1000.0, 100.0, 100.0),
            overall_length_mm=1000.0,
            overall_width_mm=100.0,
            overall_height_mm=100.0,
            part_count=0,
            bolt_count=12,
            bolt_groups=[
                BoltGroupSummary(diameter_mm=18.0, count=4, grade="8.8", bolt_type="BOLT assembly"),
                BoltGroupSummary(diameter_mm=18.0, count=8, grade="8.8", bolt_type="BOLT assembly"),
            ],
        )
        plan = MarkPlan(part_marks=True, bolt_marks=True)
        gen = BoltMarkGenerator()
        report = gen.generate(analysis, plan)
        assert len(report.marks) == 1
        assert report.marks[0].count == 12  # 4 + 8 merged
        assert report.marks[0].mark == "12*D18"
        assert report.grouped_count == 1

    def test_format_count_diameter_default(self):
        from core.assembly_analyzer import BoltGroupSummary, AssemblyAnalysis
        analysis = AssemblyAnalysis(
            position="T", name="T", assembly_type="T",
            bounding_box_mm=(1, 1, 1), overall_length_mm=1, overall_width_mm=1, overall_height_mm=1,
            part_count=0, bolt_count=7,
            bolt_groups=[BoltGroupSummary(diameter_mm=18.0, count=7, grade="8.8")],
        )
        plan = MarkPlan(part_marks=True, bolt_marks=True)
        gen = BoltMarkGenerator()  # default format
        report = gen.generate(analysis, plan)
        assert report.marks[0].mark == "7*D18"

    def test_format_count_diameter_grade(self):
        from core.assembly_analyzer import BoltGroupSummary, AssemblyAnalysis
        analysis = AssemblyAnalysis(
            position="T", name="T", assembly_type="T",
            bounding_box_mm=(1, 1, 1), overall_length_mm=1, overall_width_mm=1, overall_height_mm=1,
            part_count=0, bolt_count=7,
            bolt_groups=[BoltGroupSummary(diameter_mm=18.0, count=7, grade="8.8")],
        )
        plan = MarkPlan(part_marks=True, bolt_marks=True)
        gen = BoltMarkGenerator(format_style=BOLT_FORMAT_COUNT_DIAMETER_GRADE)
        report = gen.generate(analysis, plan)
        assert report.marks[0].mark == "7*D18 8.8"

    def test_format_full(self):
        from core.assembly_analyzer import BoltGroupSummary, AssemblyAnalysis
        analysis = AssemblyAnalysis(
            position="T", name="T", assembly_type="T",
            bounding_box_mm=(1, 1, 1), overall_length_mm=1, overall_width_mm=1, overall_height_mm=1,
            part_count=0, bolt_count=7,
            bolt_groups=[BoltGroupSummary(diameter_mm=18.0, count=7, grade="8.8", bolt_type="BOLT assembly")],
        )
        plan = MarkPlan(part_marks=True, bolt_marks=True)
        gen = BoltMarkGenerator(format_style=BOLT_FORMAT_FULL)
        report = gen.generate(analysis, plan)
        assert "7*D18" in report.marks[0].mark
        assert "8.8" in report.marks[0].mark
        assert "BOLT assembly" in report.marks[0].mark

    def test_disabled_returns_empty(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        plan.marks.bolt_marks = False
        gen = BoltMarkGenerator()
        report = gen.generate(analysis, plan.marks)
        assert len(report.marks) == 0
        assert any("disabled" in n for n in report.notes)

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        gen = BoltMarkGenerator()
        report = gen.generate(analysis, plan.marks)
        d = report.to_dict()
        assert "marks" in d
        assert "grouped_count" in d


# ======================================================================
# Hole Dimension Engine
# ======================================================================
class TestHoleDimensionEngine:
    def test_builds_dimensions_for_plate_girder(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20")
        assert isinstance(report, HoleDimensionReport)
        # PG5/1 has 3 unique bolt groups -> 3 sets × 3 dims = 9 dimensions
        assert len(report.sets) == 3
        assert len(report.all_dimensions) == 9

    def test_dimensions_categorized_as_hole(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20")
        for d in report.all_dimensions:
            assert d.category == DimensionCategory.HOLE

    def test_diameter_spacing_edge_per_set(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20")
        for s in report.sets:
            # Each set has 3 dimensions: diameter, spacing, edge
            assert "Diameter" in s.diameter_dimension.label
            assert "Spacing" in s.spacing_dimension.label
            assert "Edge" in s.edge_distance_dimension.label
            # Spacing should be 3× diameter
            assert s.spacing_dimension.model_value_mm == s.diameter_mm * 3.0
            # Edge should be 1.5× diameter
            assert s.edge_distance_dimension.model_value_mm == s.diameter_mm * 1.5

    def test_deduplicates_same_diameter_grade_type(self):
        """Two bolt groups with same diameter+grade+type produce only one set."""
        from core.assembly_analyzer import BoltGroupSummary, AssemblyAnalysis
        analysis = AssemblyAnalysis(
            position="T", name="T", assembly_type="T",
            bounding_box_mm=(1, 1, 1), overall_length_mm=1, overall_width_mm=1, overall_height_mm=1,
            part_count=0, bolt_count=20,
            bolt_groups=[
                BoltGroupSummary(diameter_mm=20.0, count=4, grade="8.8"),
                BoltGroupSummary(diameter_mm=20.0, count=6, grade="8.8"),
                BoltGroupSummary(diameter_mm=20.0, count=10, grade="8.8"),
            ],
        )
        from core.drawing_planner import DrawingPlan
        plan = DrawingPlan(
            assembly_position="T", assembly_name="T", assembly_type="T",
            overall_length_mm=1, overall_width_mm=1, overall_height_mm=1,
            part_count=0, bolt_count=20, stiffener_count=0, plate_count=0,
            has_unknown_parts=False, profile_name="t",
        )
        plan.dimensions.hole = True
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20")
        # Only 1 unique set
        assert len(report.sets) == 1
        assert report.duplicates_removed == 2  # 3-1 = 2 duplicates removed

    def test_disabled_when_plan_disables_hole(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        plan.dimensions.hole = False
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20")
        assert len(report.sets) == 0
        assert any("disabled" in n for n in report.notes)

    def test_smart_exaggeration_applied(self, mock_setup):
        """Hole dimensions should get exaggeration decisions from ExaggerationEngine."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        exag_eng = ExaggerationEngine.from_plan(plan.dimensions, scaling_mode="paper")
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20", exaggeration_engine=exag_eng)
        # At 1:20, hole diameter 18mm -> 0.9mm on paper -> should be STRONG
        # Spacing 54mm -> 2.7mm on paper -> STRONG
        # Edge 27mm -> 1.35mm on paper -> STRONG
        assert report.exaggerated_count >= 1
        # Verify the dimensions were updated in-place
        for d in report.all_dimensions:
            assert d.exaggeration is not None

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = HoleDimensionEngine()
        report = eng.build(analysis, plan, "1:20")
        d = report.to_dict()
        assert "sets" in d
        assert "all_dimensions" in d
        assert "duplicates_removed" in d


# ======================================================================
# Integration: Drawing Builder with Phase 5 Engines
# ======================================================================
class TestDrawingBuilderPhase5:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_run_produces_part_mark_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.part_mark_report is not None
        assert len(result.part_mark_report.marks) > 0

    def test_run_produces_mark_grouping_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.mark_grouping_report is not None
        # Plate girder has stiffeners that should be grouped
        assert result.mark_grouping_report.final_mark_count > 0

    def test_run_produces_mark_placement_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.mark_placement_report is not None
        assert len(result.mark_placement_report.placed) > 0

    def test_run_produces_bolt_mark_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.bolt_mark_report is not None
        assert len(result.bolt_mark_report.marks) > 0
        # Verify expected marks for PG5/1
        marks = [m.mark for m in result.bolt_mark_report.marks]
        assert "7*D18" in marks
        assert "9*D29" in marks
        assert "3*D29" in marks

    def test_run_produces_hole_dimension_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.hole_dimension_report is not None
        assert len(result.hole_dimension_report.sets) > 0

    def test_grouping_applied_to_marks_in_result(self):
        """After grouping, representative marks should have TYP suffix."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        # Plate girder has 8 stiffeners — should be grouped
        if result.mark_grouping_report.groups:
            for g in result.mark_grouping_report.groups:
                # Check that the representative's mark has a TYP suffix
                assert "TYP" in g.representative.mark or g.count == 1

    def test_to_dict_includes_phase5(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        d = result.to_dict()
        assert "part_mark_report" in d
        assert "mark_grouping_report" in d
        assert "mark_placement_report" in d
        assert "bolt_mark_report" in d
        assert "hole_dimension_report" in d

    def test_run_for_all_mock_assemblies(self):
        """Every mock assembly should produce a complete Phase 5 result."""
        snaps = self.adapter.list_assemblies()
        for snap in snaps:
            result = self.builder.run(snap, apply_to_tekla=False)
            assert result.part_mark_report is not None
            assert result.mark_placement_report is not None
            assert result.bolt_mark_report is not None
            assert result.hole_dimension_report is not None
            assert result.succeeded is True

    def test_joist_has_no_bolt_marks_when_no_bolts(self):
        """XZ123 has no bolts -> bolt_mark_report should have 0 marks."""
        snap = self.adapter.get_assembly_by_position("XZ123")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.bolt_mark_report is not None
        assert len(result.bolt_mark_report.marks) == 0
