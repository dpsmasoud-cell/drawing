"""
Phase 3 tests - Drawing Planner, View Manager, Template Handler,
Parts Table Builder, Title Block Builder, Drawing Builder.
"""
from __future__ import annotations

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.drawing_builder import DrawingBuilder, DrawingBuildResult
from core.drawing_planner import DrawingPlan, DrawingPlanner
from core.parts_table_builder import PartsTableBuilder
from core.rule_engine import get_rule_engine
from core.template_handler import TemplateHandler
from core.title_block_builder import TitleBlockBuilder
from core.view_manager import ViewManager, ViewSpec
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection


# ----------------------------------------------------------------------
# Shared fixture: provide a TeklaAdapter wired to the MockTeklaModel
# ----------------------------------------------------------------------
@pytest.fixture
def mock_adapter():
    model = MockTeklaModel()
    conn = TeklaConnection()
    conn._model = model
    conn._info.status = conn._info.status.__class__.CONNECTED
    conn._info.is_mock = True
    return TeklaAdapter(conn)


# ======================================================================
# Drawing Planner
# ======================================================================
class TestDrawingPlanner:
    def setup_method(self) -> None:
        self.planner = DrawingPlanner()
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_plan_plate_girder(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        assert plan.assembly_position == "PG5/1"
        assert plan.assembly_type == "PLATE_GIRDER"
        assert plan.profile_name == "plate_girder"
        assert plan.paper_size == "A3"
        assert plan.scale == "1:20"
        assert plan.part_count == 24
        assert plan.bolt_count == 19
        assert plan.stiffener_count == 8
        assert plan.plate_count >= 6

    def test_plan_includes_views(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        # Plate girder profile includes FRONT, TOP, SIDE, SECTION_A
        view_names = [v.name for v in plan.views]
        assert "FRONT" in view_names
        assert "TOP" in view_names
        assert "SIDE" in view_names
        assert any(v.startswith("SECTION") for v in view_names)

    def test_plan_view_rules_propagate(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        front = next(v for v in plan.views if v.name == "FRONT")
        # Default FRONT: hidden_lines=False, show_holes=True
        assert front.hidden_lines is False
        assert front.show_holes is True

    def test_plan_dimension_plan_built(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        assert plan.dimensions.overall is True
        assert plan.dimensions.stiffener is True
        assert plan.dimensions.exaggeration_threshold_mm == 5.0

    def test_plan_mark_plan_built(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        assert plan.marks.part_marks is True
        assert plan.marks.bolt_marks is True
        assert "FP" in plan.marks.plate_side_mark_prefixes
        assert "WB" in plan.marks.plate_side_mark_prefixes

    def test_plan_table_built(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        assert plan.table.enabled is True
        assert plan.table.columns == ["Mark", "Profile", "No.", "Length"]

    def test_plan_title_block_built(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        assert plan.title_block.enabled is True
        assert "drawing_title" in plan.title_block.fields
        assert "scale" in plan.title_block.fields

    def test_plan_with_paper_override(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis, paper_override="A2")
        assert plan.paper_size == "A2"

    def test_plan_with_scale_override(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis, scale_override="1:50")
        assert plan.scale == "1:50"

    def test_plan_auto_profile_picks_correctly(self):
        """If profile_name not given, infer from assembly_type."""
        snap = self.adapter.get_assembly_by_position("CL_12/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        assert plan.profile_name == "column"
        assert plan.paper_size == "A4"
        assert plan.scale == "1:15"

    def test_plan_to_dict_roundtrip(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        d = plan.to_dict()
        assert d["assembly_position"] == "PG5/1"
        assert d["paper_size"] == "A3"
        assert isinstance(d["views"], list)
        assert len(d["views"]) >= 3


# ======================================================================
# View Manager
# ======================================================================
class TestViewManager:
    def setup_method(self) -> None:
        self.vm = ViewManager()
        self.planner = DrawingPlanner()
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_build_view_specs_returns_list(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        specs = self.vm.build_view_specs(
            plan.views, paper_width_mm=297.0, paper_height_mm=420.0,
            scale="1:20", title_block_enabled=True, table_enabled=True,
        )
        assert isinstance(specs, list)
        assert len(specs) >= 3  # FRONT + TOP + SIDE (+ SECTION_A)

    def test_view_specs_have_paper_coordinates(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        specs = self.vm.build_view_specs(
            plan.views, paper_width_mm=297.0, paper_height_mm=420.0,
            scale="1:20",
        )
        for s in specs:
            assert s.width_mm > 0
            assert s.height_mm > 0
            assert s.x_mm >= 0
            assert s.y_mm >= 0
            # Must fit inside the paper
            assert s.x_mm + s.width_mm <= 297.0 + 1
            assert s.y_mm + s.height_mm <= 420.0 + 1

    def test_view_specs_inherit_scale(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        specs = self.vm.build_view_specs(
            plan.views, paper_width_mm=297.0, paper_height_mm=420.0,
            scale="1:30",
        )
        for s in specs:
            assert s.scale == "1:30"

    def test_view_specs_to_dict(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        specs = self.vm.build_view_specs(
            plan.views, paper_width_mm=297.0, paper_height_mm=420.0,
            scale="1:20",
        )
        d = specs[0].to_dict()
        assert "name" in d
        assert "x_mm" in d
        assert "scale" in d

    def test_view_specs_no_overlap_for_main_views(self):
        """FRONT and SIDE should not overlap."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        specs = self.vm.build_view_specs(
            plan.views, paper_width_mm=297.0, paper_height_mm=420.0,
            scale="1:20",
        )
        main_specs = [s for s in specs if s.view_kind == "main"]
        if len(main_specs) >= 2:
            s1, s2 = main_specs[0], main_specs[1]
            # Check no overlap
            overlap_x = not (s1.x_mm + s1.width_mm <= s2.x_mm or s2.x_mm + s2.width_mm <= s1.x_mm)
            overlap_y = not (s1.y_mm + s1.height_mm <= s2.y_mm or s2.y_mm + s2.height_mm <= s1.y_mm)
            assert not (overlap_x and overlap_y), "Main views overlap!"


# ======================================================================
# Template Handler
# ======================================================================
class TestTemplateHandler:
    def test_get_assembly_template_exists(self):
        # The placeholder assembly_template.tpl was shipped with Phase 3
        handler = TemplateHandler()
        info = handler.get_assembly_template()
        assert info.name == "assembly_template"
        assert info.exists is True
        assert info.size_bytes > 0

    def test_get_single_part_template_exists(self):
        handler = TemplateHandler()
        info = handler.get_single_part_template()
        assert info.name == "single_part_template"
        assert info.exists is True

    def test_missing_template_returns_exists_false(self):
        handler = TemplateHandler()
        handler.set_assembly_template("templates/nonexistent.tpl")
        info = handler.get_assembly_template()
        assert info.exists is False
        assert "not found" in info.error
        # Reset
        handler.set_assembly_template("templates/assembly_template.tpl")

    def test_unconfigured_template_returns_error(self):
        handler = TemplateHandler()
        handler.set_assembly_template("")
        info = handler.get_assembly_template()
        assert info.exists is False
        assert info.error == "not configured"
        # Reset
        handler.set_assembly_template("templates/assembly_template.tpl")


# ======================================================================
# Parts Table Builder
# ======================================================================
class TestPartsTableBuilder:
    def setup_method(self) -> None:
        self.builder = PartsTableBuilder()
        self.planner = DrawingPlanner()
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_build_table_for_plate_girder(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        table = self.builder.build(analysis, plan.table)
        assert table.enabled is True
        assert table.columns == ["Mark", "Profile", "No.", "Length"]
        # Plate girder has at least WB, FP, FG, ST, NU distinct rows
        assert len(table.rows) >= 4
        marks = [r.mark for r in table.rows]
        # Main web plate WB1 should be there
        assert any(m.startswith("WB/") for m in marks)

    def test_table_rows_have_count(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        table = self.builder.build(analysis, plan.table)
        for row in table.rows:
            assert row.count >= 1
            assert row.length_mm > 0
            assert row.profile != ""

    def test_table_disabled_when_plan_disabled(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        from core.drawing_planner import TablePlan
        disabled_plan = TablePlan(enabled=False)
        table = self.builder.build(analysis, disabled_plan)
        assert table.enabled is False
        assert len(table.rows) == 0

    def test_table_to_dict(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        table = self.builder.build(analysis, plan.table)
        d = table.to_dict()
        assert "columns" in d
        assert "rows" in d
        assert d["enabled"] is True


# ======================================================================
# Title Block Builder
# ======================================================================
class TestTitleBlockBuilder:
    def setup_method(self) -> None:
        self.builder = TitleBlockBuilder()
        self.planner = DrawingPlanner()
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.analyzer = AssemblyAnalyzer()

    def test_build_title_block_populates_values(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        tb = self.builder.build(analysis, plan.title_block, scale="1:20", profile_name="plate_girder")
        assert tb.enabled is True
        assert tb.values["assembly_position"] == "PG5/1"
        assert tb.values["assembly_type"] == "PLATE_GIRDER"
        assert tb.values["scale"] == "1:20"
        assert tb.values["profile"] == "plate_girder"
        assert tb.values["part_count"] == "24"
        assert tb.values["bolt_count"] == "19"
        assert "date" in tb.values

    def test_title_block_disabled(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        from core.drawing_planner import TitleBlockPlan
        disabled = TitleBlockPlan(enabled=False)
        tb = self.builder.build(analysis, disabled, scale="1:20", profile_name="plate_girder")
        assert tb.enabled is False

    def test_title_block_to_dict(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        analysis = self.analyzer.analyze(snap)
        plan = self.planner.plan(snap, analysis)
        tb = self.builder.build(analysis, plan.title_block, scale="1:20", profile_name="plate_girder")
        d = tb.to_dict()
        assert d["enabled"] is True
        assert "values" in d
        assert d["values"]["assembly_position"] == "PG5/1"


# ======================================================================
# Drawing Builder (end-to-end)
# ======================================================================
class TestDrawingBuilder:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_run_returns_build_result(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert isinstance(result, DrawingBuildResult)
        assert result.succeeded is True
        assert result.plan.assembly_position == "PG5/1"
        assert len(result.view_specs) >= 3
        assert result.parts_table is not None
        assert result.title_block is not None

    def test_run_with_explicit_profile(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, profile_name="plate_girder", apply_to_tekla=False)
        assert result.plan.profile_name == "plate_girder"
        # Phase 4: Smart Scale picks the largest scale that fits — which for PG5/1
        # (12m long) ends up on A1 at 1:100. The paper/scale are no longer the
        # profile defaults when smart_scale=True.
        assert result.scale_optimization is not None
        assert result.plan.paper_size in ("A1", "A2", "A3")  # any reasonable paper

    def test_run_with_paper_override(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, paper_override="A1", apply_to_tekla=False)
        assert result.plan.paper_size == "A1"

    def test_run_does_not_call_tekla_when_offline(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.tekla_drawing_id is None
        assert any("offline" in w.lower() for w in result.warnings)

    def test_run_for_all_mock_assemblies(self):
        """Every mock assembly should produce a successful build result."""
        snaps = self.adapter.list_assemblies()
        assert len(snaps) >= 5
        for snap in snaps:
            result = self.builder.run(snap, apply_to_tekla=False)
            assert result.succeeded is True, f"Build failed for {snap.position}: {result.errors}"
            assert len(result.view_specs) >= 1
            assert result.parts_table is not None
            assert result.title_block is not None

    def test_run_to_dict_serializable(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        d = result.to_dict()
        assert "plan" in d
        assert "view_specs" in d
        assert "parts_table" in d
        assert "title_block" in d
        assert "template" in d
        assert d["plan"]["assembly_position"] == "PG5/1"

    def test_run_template_resolves(self):
        """Builder should resolve template via TemplateHandler."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.template is not None
        assert result.template.name == "assembly_template"
        assert result.template.exists is True

    def test_run_includes_dimensions_in_plan(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.plan.dimensions.overall is True
        assert result.plan.dimensions.stiffener is True
        assert result.plan.dimensions.exaggeration_threshold_mm > 0
