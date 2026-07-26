"""
Phase 7 tests - Drawing QA Engine + Unknown Prefix Manager.
"""
from __future__ import annotations

import pytest

from core.assembly_analyzer import AssemblyAnalyzer
from core.drawing_builder import DrawingBuilder, DrawingBuildResult
from core.drawing_planner import DrawingPlanner
from core.drawing_validator import DrawingQA, QACheck, QACheckStatus, QAReport
from core.unknown_prefix_manager import (
    UnknownPrefixAction,
    UnknownPrefixEntry,
    UnknownPrefixManager,
    UnknownPrefixReport,
)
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
# Drawing QA Engine
# ======================================================================
class TestDrawingQA:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)
        self.qa = DrawingQA()

    def test_audit_returns_qa_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        assert isinstance(report, QAReport)
        assert 0 <= report.quality_score <= 100
        assert report.tier in ("good", "acceptable", "poor")
        assert len(report.checks) >= 10

    def test_audit_passes_for_plate_girder(self):
        """PG5/1 is well-formed - should pass most checks."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        # Plate girder should pass assembly_exists, paper_size_valid, scale_valid
        check_names = {c.name for c in report.checks}
        assert "assembly_exists" in check_names
        assert "paper_size_valid" in check_names
        assert "scale_valid" in check_names
        # Should have at least 8 passes
        assert report.passed_count >= 8

    def test_quality_score_caps_at_100(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        assert report.quality_score <= 100.0

    def test_audit_detects_unknown_assembly_type(self):
        """XZ123 has unknown type - QA should warn."""
        snap = self.adapter.get_assembly_by_position("XZ123")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        # Should warn on correct_assembly_type and unknown_prefixes_managed
        warn_checks = [c for c in report.checks if c.status == QACheckStatus.WARN]
        warn_names = {c.name for c in warn_checks}
        assert "correct_assembly_type" in warn_names or "unknown_prefixes_managed" in warn_names

    def test_audit_reports_warnings(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        # PG5/1 likely has high density -> should produce warnings
        assert isinstance(report.warnings, list)

    def test_audit_to_dict(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        d = report.to_dict()
        assert "quality_score" in d
        assert "tier" in d
        assert "checks" in d
        assert "warnings" in d
        assert "errors" in d
        assert "passed_count" in d

    def test_check_weights_sum(self):
        """Check weights should sum to ~100."""
        qa = DrawingQA()
        total = sum(qa.CHECK_WEIGHTS.values())
        assert 95 <= total <= 105  # allow small drift

    def test_audit_runs_all_checks(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        # Verify all expected checks are present
        expected_names = {
            "assembly_exists", "template_exists", "correct_assembly_type",
            "required_views_created", "no_major_overlaps", "no_duplicate_marks",
            "parts_classified", "bolts_marked", "required_dimensions_exist",
            "table_exists", "title_block_exists", "paper_size_valid",
            "scale_valid", "density_acceptable", "unknown_prefixes_managed",
        }
        actual_names = {c.name for c in report.checks}
        missing = expected_names - actual_names
        assert not missing, f"Missing checks: {missing}"

    def test_audit_tier_classification(self):
        """Tier should be good/acceptable/poor based on score."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        if report.quality_score >= 85:
            assert report.tier == "good"
        elif report.quality_score >= 60:
            assert report.tier == "acceptable"
        else:
            assert report.tier == "poor"

    def test_audit_summary_built(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        report = self.qa.audit(result)
        assert "passed" in report.summary
        assert "warnings" in report.summary
        assert "failures" in report.summary


# ======================================================================
# Unknown Prefix Manager
# ======================================================================
class TestUnknownPrefixManager:
    def test_record_prefix(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        entry = manager.record_prefix("XZ", sample_part="XZ123")
        assert entry.prefix == "XZ"
        assert entry.action == UnknownPrefixAction.PENDING
        assert entry.sample_part == "XZ123"

    def test_record_same_prefix_returns_existing(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        e1 = manager.record_prefix("XZ", sample_part="XZ123")
        e2 = manager.record_prefix("XZ", sample_part="XZ456")
        assert e1 is e2  # same object
        # Sample part should be from first call (already set)
        assert e2.sample_part == "XZ123"

    def test_set_action_treat_as_nu(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        manager.record_prefix("XZ", sample_part="XZ123")
        manager.set_action("XZ", UnknownPrefixAction.TREAT_AS_NU)
        assert manager.get_action("XZ") == UnknownPrefixAction.TREAT_AS_NU

    def test_set_action_ignore(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        manager.record_prefix("XX")
        manager.set_action("XX", UnknownPrefixAction.IGNORE)
        assert manager.get_action("XX") == UnknownPrefixAction.IGNORE

    def test_set_action_create_rule(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        manager.record_prefix("YY")
        manager.set_action("YY", UnknownPrefixAction.CREATE_RULE, notes="Plate girder rib")
        assert manager.get_action("YY") == UnknownPrefixAction.CREATE_RULE

    def test_get_action_pending_for_unknown(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        assert manager.get_action("UNKNOWN_PREFIX") == UnknownPrefixAction.PENDING

    def test_persistence_across_instances(self, tmp_path):
        """Decisions should persist to disk and load in a new instance."""
        path = tmp_path / "test_prefixes.json"
        m1 = UnknownPrefixManager(persist_path=path)
        m1.record_prefix("XZ", sample_part="XZ123")
        m1.set_action("XZ", UnknownPrefixAction.TREAT_AS_NU)
        # New instance, same path
        m2 = UnknownPrefixManager(persist_path=path)
        assert m2.get_action("XZ") == UnknownPrefixAction.TREAT_AS_NU
        entries = m2.list_entries()
        assert len(entries) == 1
        assert entries[0].prefix == "XZ"

    def test_report_summarizes_decisions(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        manager.record_prefix("P1")
        manager.record_prefix("P2")
        manager.record_prefix("P3")
        manager.set_action("P1", UnknownPrefixAction.TREAT_AS_NU)
        manager.set_action("P2", UnknownPrefixAction.IGNORE)
        manager.set_action("P3", UnknownPrefixAction.CREATE_RULE)

        report = manager.report()
        assert isinstance(report, UnknownPrefixReport)
        assert report.treat_as_nu_count == 1
        assert report.ignore_count == 1
        assert report.create_rule_count == 1
        assert report.pending_count == 0
        assert len(report.entries) == 3

    def test_clear_all_decisions(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        manager.record_prefix("X1")
        manager.record_prefix("X2")
        manager.clear()
        assert len(manager.list_entries()) == 0

    def test_to_dict(self, tmp_path):
        manager = UnknownPrefixManager(persist_path=tmp_path / "test_prefixes.json")
        manager.record_prefix("XZ")
        report = manager.report()
        d = report.to_dict()
        assert "entries" in d
        assert "pending_count" in d


# ======================================================================
# Integration: Drawing Builder with Phase 7
# ======================================================================
class TestDrawingBuilderPhase7:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = self.conn._info.status.__class__.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_run_produces_qa_report(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.qa_report is not None
        assert isinstance(result.qa_report, QAReport)
        assert result.qa_report.quality_score > 0

    def test_to_dict_includes_qa(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        d = result.to_dict()
        assert "qa_report" in d

    def test_qa_quality_score_in_valid_range(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert 0 <= result.qa_report.quality_score <= 100

    def test_qa_tier_set(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.qa_report.tier in ("good", "acceptable", "poor")

    def test_unknown_prefix_recorded(self, tmp_path, monkeypatch):
        """XZ123 has unknown prefix 'XZ' - should be recorded."""
        # Use a temp path for the persistence file
        from core import unknown_prefix_manager
        monkeypatch.setattr(unknown_prefix_manager, "PERSIST_PATH", tmp_path / "test_prefixes.json")
        # Also reset the singleton in the builder
        self.builder.unknown_prefix_manager = UnknownPrefixManager(
            persist_path=tmp_path / "test_prefixes.json",
        )

        snap = self.adapter.get_assembly_by_position("XZ123")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert result.plan.has_unknown_parts

        # Verify the prefix was recorded
        entries = self.builder.unknown_prefix_manager.list_entries()
        prefixes = [e.prefix for e in entries]
        assert "XZ" in prefixes

    def test_qa_warns_on_unknown_prefix(self):
        snap = self.adapter.get_assembly_by_position("XZ123")
        result = self.builder.run(snap, apply_to_tekla=False)
        # QA should warn about unknown prefixes
        warn_checks = [c for c in result.qa_report.checks if c.status == QACheckStatus.WARN]
        warn_names = {c.name for c in warn_checks}
        assert "unknown_prefixes_managed" in warn_names

    def test_qa_runs_for_all_mock_assemblies(self):
        """Every mock assembly should produce a QA report."""
        snaps = self.adapter.list_assemblies()
        for snap in snaps:
            result = self.builder.run(snap, apply_to_tekla=False)
            assert result.qa_report is not None
            assert result.qa_report.quality_score > 0
            assert result.succeeded is True

    def test_qa_summary_contains_passed_count(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert "passed" in result.qa_report.summary

    def test_qa_check_count(self):
        """QA should run all 15 checks."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        result = self.builder.run(snap, apply_to_tekla=False)
        assert len(result.qa_report.checks) >= 15
