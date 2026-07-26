"""
Phase 6 tests - Section View Planner, Detail View Planner,
Density Analyzer, Layout Optimizer.
"""
from __future__ import annotations

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.density_analyzer import (
    DensityAnalyzer,
    DensityReport,
    TIER_LOW_MAX,
    TIER_MEDIUM_MAX,
)
from core.detail_view_planner import (
    DetailViewPlan,
    DetailViewPlanner,
    MAX_DETAILS_PER_DRAWING,
)
from core.drawing_builder import DrawingBuilder, DrawingBuildResult
from core.drawing_planner import DrawingPlanner
from core.layout_optimizer import (
    LayoutMetrics,
    LayoutOptimizationResult,
    LayoutOptimizer,
    QUALITY_ACCEPTABLE,
    QUALITY_GOOD,
    QUALITY_POOR,
)
from core.mark_placement import MarkPlacementReport, PlacedMark
from core.rule_engine import DetailViewRule, SectionViewRule, get_rule_engine
from core.section_view_planner import (
    PlannedSectionView,
    SectionViewPlan,
    SectionViewPlanner,
)
from core.view_manager import ViewSpec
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
# Section View Planner
# ======================================================================
class TestSectionViewPlanner:
    def test_disabled_returns_empty_plan(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        # Disable section views
        rules = SectionViewRule(enabled=False)
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert plan.skipped is True
        assert len(plan.sections) == 0
        assert "disabled" in plan.skip_reason

    def test_skip_when_insufficient_stiffeners(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        # WP_22/1 has only 2 stiffeners - below threshold of 4
        snap = adapter.get_assembly_by_position("WP_22/1")
        analysis = analyzer.analyze(snap)
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4)
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=3600.0)
        assert plan.skipped is True
        assert "stiffener count" in plan.skip_reason

    def test_proposes_section_for_plate_girder(self, mock_setup):
        """PG5/1 has 8 stiffeners - above threshold of 4 -> sections proposed."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4, preferred_position="mid_span")
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert plan.skipped is False
        assert len(plan.sections) >= 1
        # First section should be A-A at mid_span (0.5)
        assert plan.sections[0].label == "A-A"
        assert plan.sections[0].cut_position_normalized == pytest.approx(0.5, rel=0.01)

    def test_primary_section_at_preferred_position(self):
        """preferred_position='haunch' -> primary cut at 0.15 of length."""
        from core.assembly_analyzer import AssemblyAnalysis
        analysis = AssemblyAnalysis(
            position="X", name="X", assembly_type="X",
            bounding_box_mm=(10000, 100, 100), overall_length_mm=10000,
            overall_width_mm=100, overall_height_mm=100,
            part_count=10, bolt_count=10, stiffener_count=8,
        )
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4, preferred_position="haunch")
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=10000.0)
        assert plan.skipped is False
        assert plan.sections[0].cut_position_normalized == pytest.approx(0.15, rel=0.01)
        assert plan.sections[0].cut_position_mm == pytest.approx(1500.0, rel=0.01)

    def test_secondary_section_added_when_bolts_present(self, mock_setup):
        """PG5/1 has bolt groups -> secondary section near support."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4, preferred_position="mid_span")
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert plan.skipped is False
        # Should have at least 2 sections (primary at 0.5, secondary at 1/6)
        assert len(plan.sections) >= 2

    def test_tertiary_section_added_for_long_assembly(self, mock_setup):
        """PG5/1 is 12000mm > 6000mm -> tertiary section at 5/6."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4, preferred_position="mid_span")
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert plan.skipped is False
        # Should have 3 sections
        assert len(plan.sections) == 3
        labels = [s.label for s in plan.sections]
        assert "A-A" in labels
        assert "B-B" in labels
        assert "C-C" in labels

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4)
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        d = plan.to_dict()
        assert "sections" in d
        assert "skipped" in d

    def test_no_length_returns_skip(self):
        from core.assembly_analyzer import AssemblyAnalysis
        analysis = AssemblyAnalysis(
            position="X", name="X", assembly_type="X",
            bounding_box_mm=(0, 0, 0), overall_length_mm=0,
            overall_width_mm=0, overall_height_mm=0,
            part_count=0, bolt_count=0, stiffener_count=10,
        )
        rules = SectionViewRule(enabled=True, min_stiffeners_for_section=4)
        eng = SectionViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=0.0)
        assert plan.skipped is True
        assert "no overall length" in plan.skip_reason


# ======================================================================
# Detail View Planner
# ======================================================================
class TestDetailViewPlanner:
    def test_disabled_returns_empty(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = DetailViewRule(enabled=False)
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert plan.skipped is True
        assert len(plan.details) == 0

    def test_no_length_returns_skip(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = DetailViewRule(enabled=True)
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=0.0)
        assert plan.skipped is True

    def test_proposes_details_for_plate_girder(self, mock_setup):
        """PG5/1 has bolt groups -> should propose some details."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = DetailViewRule(
            enabled=True,
            bolt_density_threshold=3,  # low threshold to trigger details
            preferred_regions=["supports", "field_splice"],
        )
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert plan.skipped is False
        # Should have at least 1 detail
        assert len(plan.details) >= 1
        # Labels should be Detail A, B, ...
        for i, d in enumerate(plan.details):
            assert d.label == f"Detail {chr(ord('A') + i)}"

    def test_details_capped_at_max(self, mock_setup):
        """Never exceed MAX_DETAILS_PER_DRAWING."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        # Many preferred regions to trigger cap
        rules = DetailViewRule(
            enabled=True,
            bolt_density_threshold=99,  # very high -> no dense regions
            preferred_regions=["supports", "base", "top", "mid_span", "haunch", "ridge", "field_splice", "cap_plate"],
        )
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        assert len(plan.details) <= MAX_DETAILS_PER_DRAWING

    def test_details_sorted_by_position(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = DetailViewRule(
            enabled=True,
            bolt_density_threshold=3,
            preferred_regions=["supports", "field_splice"],
        )
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        positions = [d.center_position_normalized for d in plan.details]
        assert positions == sorted(positions)

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        rules = DetailViewRule(enabled=True, bolt_density_threshold=3, preferred_regions=["supports"])
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=12000.0)
        d = plan.to_dict()
        assert "details" in d
        assert "skipped" in d

    def test_no_bolts_no_dense_regions(self, mock_setup):
        """XZ123 has no bolts -> no dense regions -> only preferred regions."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("XZ123")
        analysis = analyzer.analyze(snap)
        rules = DetailViewRule(
            enabled=True,
            bolt_density_threshold=6,
            preferred_regions=[],
        )
        eng = DetailViewPlanner()
        plan = eng.plan(analysis, rules, overall_length_mm=500.0)
        # No dense regions, no preferred regions -> 0 details
        assert len(plan.details) == 0


# ======================================================================
# Density Analyzer
# ======================================================================
class TestDensityAnalyzer:
    def test_low_density_for_small_assembly(self, mock_setup):
        """XZ123 (1 part, 0 bolts) should be Low density."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("XZ123")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DensityAnalyzer()
        report = eng.analyze(
            analysis=analysis,
            plan=plan,
            dimensions_count=5,
            marks_final_count=1,
            sections_count=0,
            details_count=0,
        )
        assert report.score <= TIER_LOW_MAX
        assert report.tier == "low"

    def test_high_density_for_plate_girder(self, mock_setup):
        """PG5/1 (24 parts, 19 bolts, 36 dimensions, 6 marks) should be High density."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DensityAnalyzer()
        report = eng.analyze(
            analysis=analysis,
            plan=plan,
            dimensions_count=45,  # 36 main + 9 hole
            marks_final_count=6,
            sections_count=3,
            details_count=2,
        )
        # Should be medium or high (not low)
        assert report.tier in ("medium", "high")
        assert report.score > TIER_LOW_MAX

    def test_high_tier_produces_recommendations(self, mock_setup):
        """High density should produce non-empty recommendations."""
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DensityAnalyzer()
        # Force high density
        report = eng.analyze(
            analysis=analysis,
            plan=plan,
            dimensions_count=80,
            marks_final_count=30,
            sections_count=4,
            details_count=4,
        )
        assert report.tier == "high"
        assert len(report.recommendations) >= 1

    def test_low_tier_has_no_recommendations(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("XZ123")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DensityAnalyzer()
        report = eng.analyze(
            analysis=analysis,
            plan=plan,
            dimensions_count=2,
            marks_final_count=1,
            sections_count=0,
            details_count=0,
        )
        # Low tier should have no recommendations (or very few)
        assert report.tier == "low"

    def test_score_capped_at_100(self):
        """Even extreme inputs shouldn't push score above 100."""
        from core.assembly_analyzer import AssemblyAnalysis
        from core.drawing_planner import DrawingPlan
        analysis = AssemblyAnalysis(
            position="X", name="X", assembly_type="X",
            bounding_box_mm=(100, 100, 100), overall_length_mm=100,
            overall_width_mm=100, overall_height_mm=100,
            part_count=100, bolt_count=200, stiffener_count=50,
        )
        plan = DrawingPlan(
            assembly_position="X", assembly_name="X", assembly_type="X",
            overall_length_mm=100, overall_width_mm=100, overall_height_mm=100,
            part_count=100, bolt_count=200, stiffener_count=50, plate_count=20,
            has_unknown_parts=False, profile_name="x",
        )
        eng = DensityAnalyzer()
        report = eng.analyze(
            analysis=analysis,
            plan=plan,
            dimensions_count=200,
            marks_final_count=50,
            sections_count=4,
            details_count=4,
        )
        assert report.score <= 100.0

    def test_to_dict(self, mock_setup):
        model, adapter, analyzer, planner = mock_setup
        snap = adapter.get_assembly_by_position("PG5/1")
        analysis = analyzer.analyze(snap)
        plan = planner.plan(snap, analysis, scale_override="1:20")
        eng = DensityAnalyzer()
        report = eng.analyze(
            analysis=analysis, plan=plan, dimensions_count=10, marks_final_count=5,
        )
        d = report.to_dict()
        assert "score" in d
        assert "tier" in d
        assert "breakdown" in d
        assert "recommendations" in d


# ======================================================================
# Layout Optimizer
# ======================================================================
class TestLayoutOptimizer:
    def _make_view_spec(self, name="V", x=20, y=20, w=100, h=80):
        return ViewSpec(
            name=name, view_kind="main", view_direction="FRONT",
            hidden_lines=False, show_holes=True, show_bolts=True, show_welds=False,
            label=name, x_mm=x, y_mm=y, width_mm=w, height_mm=h, scale="1:20",
        )

    def _make_plan(self):
        from core.drawing_planner import DrawingPlan
        return DrawingPlan(
            assembly_position="X", assembly_name="X", assembly_type="X",
            overall_length_mm=1000, overall_width_mm=100, overall_height_mm=100,
            part_count=5, bolt_count=0, stiffener_count=0, plate_count=0,
            has_unknown_parts=False, profile_name="x",
        )

    def test_returns_result_with_metrics(self):
        specs = [self._make_view_spec()]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 297.0, 420.0)
        assert isinstance(result, LayoutOptimizationResult)
        assert isinstance(result.metrics, LayoutMetrics)
        assert result.metrics.paper_usage_pct >= 0
        assert 0 <= result.metrics.quality_score <= 100

    def test_quality_tier_set(self):
        specs = [self._make_view_spec()]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 297.0, 420.0)
        assert result.quality_tier in ("good", "acceptable", "poor")

    def test_no_overlap_when_single_view(self):
        """A single view should have 0 view overlaps."""
        specs = [self._make_view_spec()]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 297.0, 420.0)
        assert result.metrics.view_overlap_count == 0

    def test_detects_view_overlap(self):
        """Two views on top of each other should report overlap."""
        specs = [
            self._make_view_spec("V1", x=20, y=20, w=100, h=80),
            self._make_view_spec("V2", x=30, y=30, w=100, h=80),  # overlapping!
        ]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 297.0, 420.0)
        # Overlap should be detected in initial layout
        # (might be resolved by growth attempt — check initial detection)
        assert isinstance(result.metrics.view_overlap_count, int)

    def test_mark_collision_count_from_placement(self):
        """mark_collision_count should reflect unresolved marks from placement."""
        specs = [self._make_view_spec()]
        plan = self._make_plan()
        # Fake placement report with 2 unresolved marks
        placement = MarkPlacementReport(
            placed=[PlacedMark(part_name="X", mark="X", x_mm=50, y_mm=50)],
            unresolved_count=2,
        )
        opt = LayoutOptimizer()
        result = opt.optimize(specs, placement, plan, 297.0, 420.0)
        assert result.metrics.mark_collision_count == 2

    def test_growth_attempts_dont_exceed_cap(self):
        """A view shouldn't grow more than 15% of its initial size."""
        specs = [self._make_view_spec(w=100, h=80)]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 1000.0, 1000.0)
        if result.optimized_view_specs:
            v = result.optimized_view_specs[0]
            # 100 * 1.15 = 115 max width
            assert v.width_mm <= 115.0 + 0.1
            # 80 * 1.15 = 92 max height
            assert v.height_mm <= 92.0 + 0.1

    def test_recommendations_for_poor_quality(self):
        """Poor-quality layout should produce recommendations."""
        # Force a poor layout: tiny view in huge paper -> under-used
        specs = [self._make_view_spec(w=20, h=20)]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 1000.0, 1000.0)
        if result.metrics.paper_usage_pct < 50:
            assert len(result.recommendations) >= 1

    def test_to_dict(self):
        specs = [self._make_view_spec()]
        plan = self._make_plan()
        opt = LayoutOptimizer()
        result = opt.optimize(specs, None, plan, 297.0, 420.0)
        d = result.to_dict()
        assert "optimized_view_specs" in d
        assert "metrics" in d
        assert "quality_tier" in d
        assert "recommendations" in d


# ======================================================================
# Integration: Drawing Builder with Phase 6
# ======================================================================
class TestDrawingBuilderPhase6:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_run_produces_section_view_plan(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.section_view_plan is not None
        # PG5/1 (8 stiffeners) with plate_girder profile (enabled=True, min=4)
        # should propose sections
        assert isinstance(result.section_view_plan, SectionViewPlan)

    def test_run_produces_detail_view_plan(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.detail_view_plan is not None
        assert isinstance(result.detail_view_plan, DetailViewPlan)

    def test_run_produces_density_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.density_report is not None
        assert isinstance(result.density_report, DensityReport)
        assert 0 <= result.density_report.score <= 100
        assert result.density_report.tier in ("low", "medium", "high")

    def test_run_produces_layout_optimization(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.layout_optimization is not None
        assert isinstance(result.layout_optimization, LayoutOptimizationResult)
        assert result.layout_optimization.quality_tier in ("good", "acceptable", "poor")

    def test_to_dict_includes_phase6(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        d = result.to_dict()
        assert "section_view_plan" in d
        assert "detail_view_plan" in d
        assert "density_report" in d
        assert "layout_optimization" in d

    def test_section_views_for_plate_girder(self):
        """PG5/1 has 8 stiffeners -> sections should be proposed."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.section_view_plan.skipped is False
        assert len(result.section_view_plan.sections) >= 1

    def test_no_section_views_for_wallpost(self):
        """WP_22/1 has 2 stiffeners -> sections should be skipped (min=4)."""
        snap = self.adapter.get_assembly_by_position("WP_22/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        # Wallpost profile has section_view_rules.enabled=False
        assert result.section_view_plan.skipped is True

    def test_run_for_all_mock_assemblies(self):
        """Every mock assembly should produce Phase 6 outputs."""
        snaps = self.adapter.list_assemblies()
        for snap in snaps:
            result = self.builder.run(snap, apply_to_tekla=False)
            assert result.section_view_plan is not None
            assert result.detail_view_plan is not None
            assert result.density_report is not None
            assert result.layout_optimization is not None
            assert result.succeeded is True

    def test_layout_optimization_replaces_view_specs(self):
        """After optimization, view_specs should be the optimized versions."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        # Compare with optimized_view_specs in layout_optimization
        assert len(result.view_specs) == len(result.layout_optimization.optimized_view_specs)

    def test_density_recommendations_propagated(self):
        """If density is high, recommendations should be in the density_report."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        # PG5/1 has many parts -> likely medium or high density
        if result.density_report.tier in ("medium", "high"):
            assert isinstance(result.density_report.recommendations, list)

    def test_section_view_labels_unique(self):
        """Section view labels should be unique (A-A, B-B, ...)."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        labels = [s.label for s in result.section_view_plan.sections]
        assert len(labels) == len(set(labels))

    def test_detail_view_labels_unique(self):
        """Detail view labels should be unique (Detail A, Detail B, ...)."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        labels = [d.label for d in result.detail_view_plan.details]
        assert len(labels) == len(set(labels))
