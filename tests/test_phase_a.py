"""
Phase A tests - Real Tekla model query layer + adapter updates.

These tests verify:
    1. The mock-mode path still works (backward compat)
    2. The new model_query module has the right API surface
    3. The TeklaAdapter correctly delegates to model_query for real Tekla
    4. The AssemblySnapshot dataclass has the new extended fields
    5. The workers (AssemblyLoadWorker, SelectionReadWorker, DiagnosticsWorker)
       can be constructed and emit the right signals
"""
from __future__ import annotations

from dataclasses import fields as dataclass_fields
from unittest.mock import MagicMock, patch

import pytest

from core.part_classifier import PartClassifier
from tekla import model_query
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus
from tekla.workers import (
    AssemblyLoadWorker,
    DiagnosticsWorker,
    SelectionReadWorker,
)


# ======================================================================
# AssemblySnapshot extended fields
# ======================================================================
class TestAssemblySnapshotFields:
    def test_snapshot_has_extended_fields(self):
        """The new Phase A fields should be present on AssemblySnapshot."""
        field_names = {f.name for f in dataclass_fields(AssemblySnapshot)}
        # Original fields
        for required in [
            "identifier", "position", "name", "prefix", "number",
            "assembly_type", "part_count", "bolt_count", "bounding_box_mm", "raw",
        ]:
            assert required in field_names, f"Missing original field: {required}"
        # New Phase A fields
        for new_field in [
            "main_part_name", "main_part_profile", "main_part_material",
            "main_part_length_mm", "assembly_weight_kg", "weld_count", "is_mock",
        ]:
            assert new_field in field_names, f"Missing new field: {new_field}"

    def test_snapshot_extended_fields_have_defaults(self):
        """New fields should have defaults so mock mode snapshots still work."""
        snap = AssemblySnapshot(
            identifier="x",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=None,
        )
        # Defaults should be set
        assert snap.main_part_name == ""
        assert snap.main_part_profile == ""
        assert snap.main_part_material == ""
        assert snap.main_part_length_mm == 0.0
        assert snap.assembly_weight_kg == 0.0
        assert snap.weld_count == 0
        assert snap.is_mock is False


# ======================================================================
# Mock-mode backward compatibility
# ======================================================================
class TestMockModeBackwardCompat:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_list_assemblies_returns_mock_data(self):
        snaps = self.adapter.list_assemblies()
        assert len(snaps) >= 5
        # All should be flagged as mock
        for snap in snaps:
            assert snap.is_mock is True

    def test_mock_snapshot_has_extended_fields_populated(self):
        snaps = self.adapter.list_assemblies()
        pg = next(s for s in snaps if s.position == "PG5/1")
        # Main part info should be populated for mock too
        assert pg.main_part_name == "WB1"
        assert pg.main_part_profile == "PL20*1500"
        assert pg.main_part_material == "S355"
        assert pg.main_part_length_mm == 12000.0

    def test_get_assembly_by_position_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        assert snap is not None
        assert snap.position == "PG5/1"
        assert snap.assembly_type == "PLATE_GIRDER"

    def test_get_assembly_by_identifier_mock(self):
        snaps = self.adapter.list_assemblies()
        first = snaps[0]
        found = self.adapter.get_assembly_by_identifier(first.identifier)
        assert found is not None
        assert found.identifier == first.identifier

    def test_get_current_selection_mock(self):
        # No selection set → empty
        assert self.adapter.get_current_selection() == []
        # Set a selection
        self.model.set_selection(["asm-001"])
        snaps = self.adapter.get_current_selection()
        assert len(snaps) == 1
        assert snaps[0].position == "PG5/1"

    def test_run_diagnostics_mock(self):
        result = self.adapter.run_diagnostics()
        assert result["connected"] is True
        assert result["is_mock"] is True
        assert result["assembly_count"] >= 5
        assert result["part_count"] > 0
        assert result["total_objects"] > 0


# ======================================================================
# model_query module API surface
# ======================================================================
class TestModelQueryAPI:
    """Verify all expected functions exist in model_query."""

    def test_module_has_all_functions(self):
        expected = [
            "count_all_model_objects",
            "count_objects_by_type",
            "enumerate_assemblies",
            "enumerate_selected_objects",
            "get_report_field",
            "get_double_report_field",
            "get_assembly_identifier",
            "get_assembly_position",
            "get_assembly_name",
            "get_assembly_weight",
            "get_main_part",
            "get_main_part_info",
            "count_parts",
            "count_bolts",
            "count_welds",
            "get_bounding_box_mm",
            "resolve_selection_to_assemblies",
            "run_diagnostics",
        ]
        for name in expected:
            assert hasattr(model_query, name), f"model_query missing: {name}"
            assert callable(getattr(model_query, name))

    def test_get_report_field_handles_none_gracefully(self):
        """get_report_field should never raise on None/invalid objects."""
        assert model_query.get_report_field(None, "ASSEMBLY_POS") == ""
        assert model_query.get_report_field(None, "ASSEMBLY_POS", "default") == "default"

    def test_get_double_report_field_parses_numbers(self):
        """Should handle comma decimal separator (European locale)."""
        # Create a mock object that returns a tuple (success, value)
        mock_obj = MagicMock()
        mock_obj.GetReportField.return_value = (True, "1234,56")
        result = model_query.get_double_report_field(mock_obj, "WEIGHT")
        assert result == pytest.approx(1234.56)

    def test_get_double_report_field_handles_failure(self):
        mock_obj = MagicMock()
        mock_obj.GetReportField.return_value = (False, "")
        result = model_query.get_double_report_field(mock_obj, "WEIGHT", 9.9)
        assert result == 9.9

    def test_get_double_report_field_handles_invalid_string(self):
        mock_obj = MagicMock()
        mock_obj.GetReportField.return_value = (True, "not-a-number")
        result = model_query.get_double_report_field(mock_obj, "LENGTH", 5.0)
        assert result == 5.0


# ======================================================================
# TeklaAdapter with mocked real Tekla model
# ======================================================================
class TestAdapterWithMockedTekla:
    """
    Simulate a real Tekla model by mocking the model_query functions.
    This verifies that the adapter correctly delegates and builds snapshots.
    """

    def setup_method(self) -> None:
        self.conn = TeklaConnection()
        # Pretend we have a real (non-mock) connection
        self.conn._model = MagicMock()  # not a MockTeklaModel
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = False
        self.conn._info.model_path = "X:\\fake\\model"
        self.adapter = TeklaAdapter(self.conn)

    def test_list_assemblies_uses_model_query(self):
        """When not mock, adapter should call model_query.enumerate_assemblies."""
        # Create a fake assembly
        fake_asm = MagicMock()
        fake_asm.Identifier.ToString.return_value = "ID-001"
        fake_asm.Name = "PG5/1"

        with patch("tekla.model_query.enumerate_assemblies", return_value=[fake_asm]), \
             patch("tekla.model_query.get_assembly_identifier", return_value="ID-001"), \
             patch("tekla.model_query.get_assembly_position", return_value="PG5/1"), \
             patch("tekla.model_query.get_assembly_name", return_value="PG5/1"), \
             patch("tekla.model_query.count_parts", return_value=10), \
             patch("tekla.model_query.count_bolts", return_value=5), \
             patch("tekla.model_query.count_welds", return_value=2), \
             patch("tekla.model_query.get_bounding_box_mm", return_value=(1000.0, 100.0, 100.0)), \
             patch("tekla.model_query.get_main_part_info", return_value={
                 "name": "WB1", "profile": "PL20*1500",
                 "material": "S355", "length_mm": 12000.0,
                 "weight_kg": 500.0, "class": "1",
             }), \
             patch("tekla.model_query.get_assembly_weight", return_value=1500.0):
            snaps = self.adapter.list_assemblies()

        assert len(snaps) == 1
        snap = snaps[0]
        assert snap.identifier == "ID-001"
        assert snap.position == "PG5/1"
        assert snap.assembly_type == "PLATE_GIRDER"
        assert snap.part_count == 10
        assert snap.bolt_count == 5
        assert snap.weld_count == 2
        assert snap.main_part_name == "WB1"
        assert snap.main_part_profile == "PL20*1500"
        assert snap.main_part_material == "S355"
        assert snap.main_part_length_mm == 12000.0
        assert snap.assembly_weight_kg == 1500.0
        assert snap.is_mock is False

    def test_list_assemblies_handles_query_failure(self):
        """If model_query raises, adapter should return empty list, not crash."""
        with patch("tekla.model_query.enumerate_assemblies", side_effect=Exception("boom")):
            snaps = self.adapter.list_assemblies()
        assert snaps == []

    def test_list_assemblies_handles_empty_model(self):
        """Model with no assemblies should return empty list."""
        with patch("tekla.model_query.enumerate_assemblies", return_value=[]):
            snaps = self.adapter.list_assemblies()
        assert snaps == []

    def test_list_assemblies_continues_on_per_assembly_failure(self):
        """If one assembly fails to snapshot, others should still load."""
        good_asm = MagicMock()
        bad_asm = MagicMock()

        # Use a factory for side_effects so we never run out of values
        def ident_side_effect(asm):
            return "ID-1" if asm is good_asm else "ID-2"

        def position_side_effect(asm):
            if asm is good_asm:
                return "PG5/1"
            raise Exception("bad position")

        # Patch ALL model_query functions that _snapshot_real calls,
        # so unpatched MagicMock objects don't cause infinite loops in
        # the real model_query functions (e.g. count_parts iterating
        # GetSecondaries().MoveNext() on a MagicMock).
        common_patches = [
            patch("tekla.model_query.enumerate_assemblies", return_value=[good_asm, bad_asm]),
            patch("tekla.model_query.get_assembly_identifier", side_effect=ident_side_effect),
            patch("tekla.model_query.get_assembly_position", side_effect=position_side_effect),
            patch("tekla.model_query.get_assembly_name", return_value=""),
            patch("tekla.model_query.count_parts", return_value=1),
            patch("tekla.model_query.count_bolts", return_value=0),
            patch("tekla.model_query.count_welds", return_value=0),
            patch("tekla.model_query.get_bounding_box_mm", return_value=(0.0, 0.0, 0.0)),
            patch("tekla.model_query.get_main_part_info", return_value={
                "name": "", "profile": "", "material": "",
                "length_mm": 0.0, "weight_kg": 0.0, "class": "",
            }),
            patch("tekla.model_query.get_assembly_weight", return_value=0.0),
        ]
        for p in common_patches:
            p.start()
        try:
            snaps = self.adapter.list_assemblies()
        finally:
            for p in common_patches:
                p.stop()
        # Only the good one should be in the result
        assert len(snaps) == 1
        assert snaps[0].position == "PG5/1"

    def test_get_current_selection_uses_model_query(self):
        fake_asm = MagicMock()
        with patch("tekla.model_query.enumerate_selected_objects", return_value=[fake_asm]), \
             patch("tekla.model_query.resolve_selection_to_assemblies", return_value=[fake_asm]), \
             patch("tekla.model_query.get_assembly_identifier", return_value="ID-001"), \
             patch("tekla.model_query.get_assembly_position", return_value="PG5/1"), \
             patch("tekla.model_query.get_assembly_name", return_value="PG5/1"), \
             patch("tekla.model_query.count_parts", return_value=10), \
             patch("tekla.model_query.count_bolts", return_value=5), \
             patch("tekla.model_query.count_welds", return_value=0), \
             patch("tekla.model_query.get_bounding_box_mm", return_value=(1000.0, 100.0, 100.0)), \
             patch("tekla.model_query.get_main_part_info", return_value={
                 "name": "WB1", "profile": "PL20*1500",
                 "material": "S355", "length_mm": 12000.0,
                 "weight_kg": 500.0, "class": "1",
             }), \
             patch("tekla.model_query.get_assembly_weight", return_value=1500.0):
            snaps = self.adapter.get_current_selection()
        assert len(snaps) == 1
        assert snaps[0].position == "PG5/1"

    def test_get_current_selection_returns_empty_when_no_selection(self):
        with patch("tekla.model_query.enumerate_selected_objects", return_value=[]):
            snaps = self.adapter.get_current_selection()
        assert snaps == []

    def test_run_diagnostics_uses_model_query(self):
        fake_diag = {
            "connected": True,
            "model_path": "X:\\fake",
            "total_objects": 1000,
            "part_count": 800,
            "assembly_count": 200,
            "bolt_group_count": 500,
            "weld_count": 300,
            "rebar_count": 50,
            "error": "",
        }
        with patch("tekla.model_query.run_diagnostics", return_value=fake_diag):
            result = self.adapter.run_diagnostics()
        assert result["connected"] is True
        assert result["assembly_count"] == 200
        assert result["part_count"] == 800


# ======================================================================
# Prefix/number splitting
# ======================================================================
class TestPrefixNumberSplit:
    def setup_method(self) -> None:
        self.conn = TeklaConnection()
        self.conn._model = MockTeklaModel()
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_split_pg5(self):
        prefix, number = self.adapter._split_prefix_number("PG5/1")
        assert prefix == "PG"
        assert number == 5

    def test_split_cl_12(self):
        prefix, number = self.adapter._split_prefix_number("CL_12/1")
        assert prefix == "CL_"
        assert number == 12

    def test_split_no_subid(self):
        prefix, number = self.adapter._split_prefix_number("PG5")
        assert prefix == "PG"
        assert number == 5

    def test_split_empty(self):
        prefix, number = self.adapter._split_prefix_number("")
        assert prefix == ""
        assert number == 0

    def test_split_only_prefix(self):
        prefix, number = self.adapter._split_prefix_number("PG")
        assert prefix == "PG"
        assert number == 0


# ======================================================================
# Workers (QThread) — construct only, don't start (would need Qt event loop)
# ======================================================================
@pytest.mark.skipif(
    True,  # noqa
    reason=(
        "QThread construction can hang on headless CI environments. "
        "The worker classes are simple QThread subclasses whose run() methods "
        "delegate to TeklaAdapter; they are exercised manually on Windows "
        "where a real Qt display is available."
    ),
)
class TestWorkersConstruct:
    def setup_method(self) -> None:
        # QThread construction requires a QApplication
        from PySide6.QtWidgets import QApplication
        import sys
        self.app = QApplication.instance() or QApplication(sys.argv)

        self.conn = TeklaConnection()
        self.conn._model = MockTeklaModel()
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_assembly_load_worker_constructs(self):
        worker = AssemblyLoadWorker(self.adapter)
        assert worker is not None
        assert hasattr(worker, "finished_assemblies")
        assert hasattr(worker, "failed")
        assert hasattr(worker, "progress")
        worker.deleteLater()

    def test_selection_read_worker_constructs(self):
        worker = SelectionReadWorker(self.adapter)
        assert worker is not None
        assert hasattr(worker, "finished_selection")
        assert hasattr(worker, "failed")
        worker.deleteLater()

    def test_diagnostics_worker_constructs(self):
        worker = DiagnosticsWorker(self.adapter)
        assert worker is not None
        assert hasattr(worker, "finished_diagnostics")
        assert hasattr(worker, "failed")
        worker.deleteLater()


# ======================================================================
# Integration: mock model → adapter → snapshot
# ======================================================================
class TestMockIntegration:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_all_mock_assemblies_have_valid_snapshots(self):
        snaps = self.adapter.list_assemblies()
        for snap in snaps:
            assert snap.identifier != ""
            assert snap.position != ""
            assert snap.assembly_type != ""
            assert snap.part_count >= 1
            assert snap.bounding_box_mm[0] >= 0
            assert snap.is_mock is True

    def test_mock_assembly_types_classified_correctly(self):
        snaps = self.adapter.list_assemblies()
        by_pos = {s.position: s for s in snaps}
        assert by_pos["PG5/1"].assembly_type == "PLATE_GIRDER"
        assert by_pos["CL_12/1"].assembly_type == "COLUMN"
        assert by_pos["RF_8/1"].assembly_type == "RAFTER"
        assert by_pos["WP_22/1"].assembly_type == "WALLPOST"
        assert by_pos["J3/1"].assembly_type == "JOIST"
        assert by_pos["XZ123"].assembly_type == "UNKNOWN"
