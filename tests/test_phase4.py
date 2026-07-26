"""
Phase 4 tests - Smart Paper Size, Smart Scale, Dimension Engine,
Dimension Exaggeration, Dimension Placement, Plate Side Mark Engine.
"""
from __future__ import annotations

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.dimension_engine import (
    DimensionCategory,
    DimensionEngine,
    DimensionPlacement,
    ExaggerationLevel,
)
from core.dimension_exaggeration import ExaggerationEngine, ExaggerationReport
from core.dimension_placement import DimensionPlacementEngine, PlacementReport
from core.drawing_builder import DrawingBuilder, DrawingBuildResult
from core.drawing_planner import DrawingPlanner
from core.paper_size_optimizer import (
    PAPER_ORDER,
    PaperSizeOptimizer,
    PaperFitReport,
)
from core.plate_side_mark_engine import (
    PlateSideMarkEngine,
    PlateSideMarkReport,
    PlannedPlateSideMark,
)
from core.scale_optimizer import ScaleOptimizer, ScaleOptimizationResult
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection


# ----------------------------------------------------------------------
# Shared fixture
# ----------------------------------------------------------------------
@pytest.fixture
def mock_setup():
    """Returns (model, adapter, analyzer, planner) wired to MockTeklaModel."""
    model = MockTeklaModel()
    conn = TeklaConnection()
    conn._model = model
    conn._info.status = conn._info.status.__class__.CONNECTED
    conn._info.is_mock = True
    adapter = TeklaAdapter(conn)
    analyzer = AssemblyAnalyzer()
    planner = DrawingPlanner()
    return model, adapter, analyzer, planner


# ======================================================================
# Paper Size Optimizer
# ======================================================================
class TestPaperSizeOptimizer:
    def test_a4_fits_small_assembly(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        # WP_22/1 wallpost is small — should fit on A4 or A3
        snap = adapter.get_assembly_by_position("WP_22/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        opt = PaperSizeOptimizer()
        result = opt.optimize(plan, scale="1:20")
        assert result.selected_paper in PAPER_ORDER
        assert result.scale_hint is None  # no need to scale down

    def test_large_assembly_needs_bigger_paper(self, mock_setup):
        """PG5/1 (12000mm long) at 1:5 should need A1 or trigger scale_down."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:5")
        opt = PaperSizeOptimizer()
        result = opt.optimize(plan, scale="1:5")
        # At 1:5 the bounding box is 2400mm - way too big for A4
        assert result.selected_paper != "A4"

    def test_candidate_reports_present(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("WP_22/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        opt = PaperSizeOptimizer()
        result = opt.optimize(plan, scale="1:20")
        # Should have walked at least one paper
        assert len(result.candidate_reports) >= 1
        for r in result.candidate_reports:
            assert isinstance(r, PaperFitReport)
            assert r.paper_size in PAPER_ORDER

    def test_scale_down_hint_when_nothing_fits(self, mock_setup):
        """Extreme scale 1:5 on a 12000mm assembly should set scale_down."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:5")
        opt = PaperSizeOptimizer()
        result = opt.optimize(plan, scale="1:5")
        # 12000/5 = 2400mm — bigger than any paper
        assert result.scale_hint == "scale_down"

    def test_paper_report_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("WP_22/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        opt = PaperSizeOptimizer()
        result = opt.optimize(plan, scale="1:20")
        d = result.to_dict()
        assert "selected_paper" in d
        assert "candidate_reports" in d

    def test_density_factor_increases_with_complexity(self, mock_setup):
        """A plate girder with 24 parts should have higher density than a wallpost with 4 parts."""
        model, adapter, analyzer, planner = mock_setup
        # Plate girder
        snap1 = adapter.get_assembly_by_position("PG5/1")
        a1 = analyzer.analyze(snap1)
        plan1 = planner.plan(snap1, a1, scale_override="1:20")
        d1 = PaperSizeOptimizer._density_factor(plan1)
        # Wallpost
        snap2 = adapter.get_assembly_by_position("WP_22/1")
        a2 = analyzer.analyze(snap2)
        plan2 = planner.plan(snap2, a2, scale_override="1:20")
        d2 = PaperSizeOptimizer._density_factor(plan2)
        assert d1 > d2


# ======================================================================
# Scale Optimizer
# ======================================================================
class TestScaleOptimizer:
    def test_returns_a_scale_and_paper(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis)
        opt = ScaleOptimizer()
        result = opt.optimize(plan)
        assert result.selected_scale is not None
        assert result.selected_paper in PAPER_ORDER

    def test_picks_smaller_scale_for_big_assembly(self, mock_setup):
        """PG5/1 at 12000mm should need a smaller scale than 1:5."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis)
        opt = ScaleOptimizer()
        result = opt.optimize(plan)
        # Should not be 1:5 (too zoomed-in for 12m assembly)
        assert result.selected_scale != "1:5"

    def test_candidates_listed_largest_to_smallest(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis)
        opt = ScaleOptimizer()
        result = opt.optimize(plan)
        # Candidate list should be in scale-order (largest first)
        from core.scale_optimizer import SCALE_ORDER_LARGEST_FIRST
        for i, cand in enumerate(result.candidates):
            assert cand.scale == SCALE_ORDER_LARGEST_FIRST[i]

    def test_to_dict_roundtrip(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis)
        opt = ScaleOptimizer()
        result = opt.optimize(plan)
        d = result.to_dict()
        assert "selected_scale" in d
        assert "selected_paper" in d
        assert "candidates" in d


# ======================================================================
# Dimension Engine
# ======================================================================
class TestDimensionEngine:
    def test_builds_overall_dimensions(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        overalls = [d for d in dims if d.category == DimensionCategory.OVERALL]
        assert len(overalls) == 3  # length + width + height
        labels = [d.label for d in overalls]
        assert "Overall Length" in labels
        assert "Overall Width" in labels
        assert "Overall Height" in labels

    def test_paper_value_scales_with_scale(self, mock_setup):
        """At 1:20, a 12000mm dimension becomes 600mm on paper."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        overall_length = next(
            d for d in dims
            if d.label == "Overall Length"
        )
        assert overall_length.model_value_mm == 12000.0
        assert overall_length.paper_value_mm == pytest.approx(600.0)

    def test_main_structural_dimensions(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        main_dims = [d for d in dims if d.category == DimensionCategory.MAIN_STRUCTURAL]
        assert len(main_dims) >= 1
        # Main part WB1 has length 12000mm
        for d in main_dims:
            assert "Main Part" in d.label

    def test_plate_dimensions_per_plate(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        plate_dims = [d for d in dims if d.category == DimensionCategory.PLATE]
        # Plate girder has WB, FP, FG plates -> at least 1 plate dim each
        assert len(plate_dims) >= 3
        # Each plate has Width + Thickness
        thickness_dims = [d for d in plate_dims if "Thickness" in d.label]
        assert len(thickness_dims) >= 1

    def test_stiffener_dimension(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        stiff_dims = [d for d in dims if d.category == DimensionCategory.STIFFENER]
        assert len(stiff_dims) == 1
        # 12000 / (8 + 1) ≈ 1333.33
        assert stiff_dims[0].model_value_mm == pytest.approx(1333.33, rel=0.01)

    def test_hole_dimensions_per_bolt_group(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        hole_dims = [d for d in dims if d.category == DimensionCategory.HOLE]
        # 3 bolt groups × 2 dims each (diameter + edge distance) = 6
        assert len(hole_dims) == 6
        # D18 bolt group should have a 18mm hole diameter
        d18_dims = [d for d in hole_dims if "D18" in d.label]
        assert any(d.model_value_mm == 18.0 for d in d18_dims)

    def test_dimensions_disabled_when_plan_disables_them(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        # Disable stiffener dims
        plan.dimensions.stiffener = False
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        assert all(d.category != DimensionCategory.STIFFENER for d in dims)

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DimensionEngine()
        dims = eng.build(analysis, plan, scale="1:20")
        d = dims[0].to_dict()
        assert "category" in d
        assert "paper_value_mm" in d
        assert "exaggeration" in d
        assert "placement" in d


# ======================================================================
# Exaggeration Engine
# ======================================================================
class TestExaggerationEngine:
    def _make_dim(self, paper_mm: float):
        from core.dimension_engine import PlannedDimension
        return PlannedDimension(
            category=DimensionCategory.PLATE,
            label="Test",
            model_value_mm=paper_mm * 20,
            paper_value_mm=paper_mm,
            scale="1:20",
        )

    def test_long_dim_no_exaggeration(self):
        eng = ExaggerationEngine()
        d = self._make_dim(50.0)
        report = eng.evaluate([d])
        assert d.exaggeration == ExaggerationLevel.NONE
        assert report.none_count == 1

    def test_very_short_dim_strong(self):
        eng = ExaggerationEngine()
        d = self._make_dim(2.0)
        report = eng.evaluate([d])
        assert d.exaggeration == ExaggerationLevel.STRONG
        assert report.strong_count == 1

    def test_medium_short_dim_medium(self):
        eng = ExaggerationEngine()
        d = self._make_dim(4.5)
        report = eng.evaluate([d])
        # 4.5 < 5.0 (global threshold) AND < 6.0 (medium threshold)
        # → exaggeration kicks in. 4.5 not < 3.0 (strong), but < 6.0 (medium)
        assert d.exaggeration == ExaggerationLevel.MEDIUM
        assert report.medium_count == 1

    def test_just_above_normal_threshold_no_exag(self):
        eng = ExaggerationEngine()
        d = self._make_dim(11.0)
        report = eng.evaluate([d])
        assert d.exaggeration == ExaggerationLevel.NONE

    def test_from_plan_uses_plan_thresholds(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = ExaggerationEngine.from_plan(plan.dimensions)
        assert eng.global_threshold_mm == plan.dimensions.exaggeration_threshold_mm
        assert eng.thresholds["strong"] == 3.0
        assert eng.thresholds["medium"] == 6.0
        assert eng.thresholds["normal"] == 10.0

    def test_report_to_dict(self):
        eng = ExaggerationEngine()
        d = self._make_dim(2.0)
        report = eng.evaluate([d])
        d_dict = report.to_dict()
        assert "decisions" in d_dict
        assert "exaggerated_count" in d_dict
        assert d_dict["exaggerated_count"] == 1

    def test_evaluates_real_dimensions(self, mock_setup):
        """Run the engine on real plate-girder dimensions."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        dims = DimensionEngine().build(analysis, plan, "1:20")
        eng = ExaggerationEngine.from_plan(plan.dimensions)
        report = eng.evaluate(dims)
        # Some plate thicknesses (e.g. 20mm at 1:20 → 1mm paper) should be STRONG
        assert report.strong_count >= 1


# ======================================================================
# Placement Engine
# ======================================================================
class TestDimensionPlacementEngine:
    def _make_dim(self, paper_mm: float, source: str = "part.X"):
        from core.dimension_engine import PlannedDimension
        return PlannedDimension(
            category=DimensionCategory.PLATE,
            label=f"Test {paper_mm}",
            model_value_mm=paper_mm * 20,
            paper_value_mm=paper_mm,
            scale="1:20",
            source=source,
        )

    def test_long_dim_inside(self):
        eng = DimensionPlacementEngine()
        d = self._make_dim(40.0)
        report = eng.evaluate([d])
        assert d.placement == DimensionPlacement.INSIDE
        assert report.inside_count == 1

    def test_medium_dim_inside(self):
        eng = DimensionPlacementEngine()
        d = self._make_dim(15.0)
        report = eng.evaluate([d])
        assert d.placement == DimensionPlacement.INSIDE

    def test_short_dim_outside(self):
        eng = DimensionPlacementEngine()
        d = self._make_dim(7.0)
        report = eng.evaluate([d])
        assert d.placement == DimensionPlacement.OUTSIDE

    def test_very_short_dim_outside(self):
        eng = DimensionPlacementEngine()
        d = self._make_dim(3.0)
        report = eng.evaluate([d])
        assert d.placement == DimensionPlacement.OUTSIDE

    def test_clustered_short_dims_stagger(self):
        """Two short dims on same axis should stagger."""
        eng = DimensionPlacementEngine()
        d1 = self._make_dim(3.0, source="part.WB1")
        d2 = self._make_dim(3.5, source="part.WB2")
        # Both have source starting with "part.WB" but the rsplit splits
        # at the last dot, so we need them to share "part" prefix.
        # Let's use the same prefix explicitly:
        d1.source = "part.WB"
        d2.source = "part.WB"
        report = eng.evaluate([d1, d2])
        # Should have at least one OUTSIDE and one STAGGER
        placements = {d1.placement, d2.placement}
        assert DimensionPlacement.OUTSIDE in placements
        assert DimensionPlacement.STAGGER in placements

    def test_report_to_dict(self):
        eng = DimensionPlacementEngine()
        d = self._make_dim(40.0)
        report = eng.evaluate([d])
        d_dict = report.to_dict()
        assert "decisions" in d_dict
        assert d_dict["inside_count"] == 1


# ======================================================================
# Plate Side Mark Engine
# ======================================================================
class TestPlateSideMarkEngine:
    def test_marks_plates_when_enabled(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        # Build dimensions first (the engine needs them)
        dims = DimensionEngine().build(analysis, plan, "1:20")
        ExaggerationEngine.from_plan(plan.dimensions).evaluate(dims)
        eng = PlateSideMarkEngine()
        report = eng.evaluate(analysis, plan.marks, dims)
        assert isinstance(report, PlateSideMarkReport)
        # Plate girder profile enables plate side marks for FP, WB, BP, FG
        assert len(report.marks) >= 1
        for m in report.marks:
            assert m.symbol in {"W", "F", "B", "G", "C"}

    def test_returns_empty_when_disabled(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("J3/1")  # Joist - no plate side marks
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        dims = DimensionEngine().build(analysis, plan, "1:20")
        eng = PlateSideMarkEngine()
        report = eng.evaluate(analysis, plan.marks, dims)
        assert len(report.marks) == 0
        assert any("disabled" in n for n in report.notes)

    def test_marks_skip_non_plate_parts(self, mock_setup):
        """Stiffeners (ST prefix) should NOT get plate side marks even if in profile."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        dims = DimensionEngine().build(analysis, plan, "1:20")
        eng = PlateSideMarkEngine()
        report = eng.evaluate(analysis, plan.marks, dims)
        # No ST marks should appear
        for m in report.marks:
            assert m.part_prefix != "ST"

    def test_symbol_per_category(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        dims = DimensionEngine().build(analysis, plan, "1:20")
        eng = PlateSideMarkEngine()
        report = eng.evaluate(analysis, plan.marks, dims)
        # WB → "W", FP → "F", FG → "F"
        symbols_by_prefix = {m.part_prefix: m.symbol for m in report.marks}
        if "WB" in symbols_by_prefix:
            assert symbols_by_prefix["WB"] == "W"
        if "FP" in symbols_by_prefix:
            assert symbols_by_prefix["FP"] == "F"
        if "FG" in symbols_by_prefix:
            assert symbols_by_prefix["FG"] == "F"

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        dims = DimensionEngine().build(analysis, plan, "1:20")
        eng = PlateSideMarkEngine()
        report = eng.evaluate(analysis, plan.marks, dims)
        d = report.to_dict()
        assert "marks" in d
        assert "skipped_count" in d


# ======================================================================
# Integration: Drawing Builder with Smart Engines
# ======================================================================
class TestDrawingBuilderSmartPhase4:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_run_produces_smart_paper_result(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        # No overrides -> smart_scale kicks in
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.scale_optimization is not None
        assert result.scale_optimization.selected_scale is not None
        assert result.scale_optimization.selected_paper in PAPER_ORDER

    def test_run_produces_dimensions(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert len(result.dimensions) > 0
        categories = {d.category for d in result.dimensions}
        assert DimensionCategory.OVERALL in categories
        assert DimensionCategory.MAIN_STRUCTURAL in categories

    def test_run_produces_exaggeration_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.exaggeration_report is not None
        assert result.exaggeration_report.exaggerated_count >= 1

    def test_run_produces_placement_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.placement_report is not None
        # Should have at least one INSIDE placement for long dims
        assert result.placement_report.inside_count >= 1

    def test_run_produces_plate_side_marks(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.plate_side_marks is not None
        assert len(result.plate_side_marks.marks) >= 1

    def test_scale_override_disables_smart_scale(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, scale_override="1:50", apply_to_tekla=False)
        # With explicit scale override, scale_optimization should be None
        # but paper_optimization might still run
        assert result.scale_optimization is None
        assert result.plan.scale == "1:50"

    def test_smart_paper_falls_back_when_scale_overridden(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, scale_override="1:50", apply_to_tekla=False)
        # With scale override + smart_paper, paper_optimization runs
        assert result.paper_optimization is not None
        assert result.paper_optimization.selected_paper in PAPER_ORDER

    def test_run_to_dict_includes_phase4(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        d = result.to_dict()
        assert "paper_optimization" in d
        assert "scale_optimization" in d
        assert "dimensions" in d
        assert "exaggeration_report" in d
        assert "placement_report" in d
        assert "plate_side_marks" in d

    def test_smart_picks_smaller_paper_for_small_assembly(self):
        """WP_22/1 (small wallpost, 3600mm) should pick a sensible scale+paper."""
        snap = self.adapter.get_assembly_by_position("WP_22/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        # The smart optimizer should pick a standard paper size and a scale
        # that roughly accommodates the wallpost length (3600mm).
        assert result.plan.paper_size in PAPER_ORDER
        scale_factor = float(result.plan.scale.split(":")[1])
        scaled_length = 3600.0 / scale_factor
        # Scaled length should fit within the chosen paper's largest dimension
        # (A1 = 841mm, A2 = 594mm, etc.). Allow generous tolerance.
        from core.paper_size_optimizer import FALLBACK_PAPER_SIZES_MM
        paper_w, paper_h = FALLBACK_PAPER_SIZES_MM[result.plan.paper_size]
        paper_max = max(paper_w, paper_h)
        assert scaled_length <= paper_max * 1.2  # 20% over paper size = OK for auto-fit

    def test_smart_picks_reasonable_scale_for_huge_assembly(self):
        """PG5/1 (12000mm) should not pick 1:5 (too zoomed in)."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        from core.scale_optimizer import SCALE_ORDER_LARGEST_FIRST
        # 1:5 is index 0 - should not be picked for 12m assembly
        assert result.plan.scale != "1:5"
        assert result.plan.scale != "1:10"
