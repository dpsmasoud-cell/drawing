"""
Phase B tests - Real Tekla selection reading + Diagnostics.

Tests cover:
    1. resolve_selection_to_assemblies — all selection scenarios
    2. _find_parent_assembly — multiple fallback strategies
    3. describe_selection — diagnostic summary
    4. TeklaAdapter.describe_current_selection
    5. Mock-mode backward compatibility for selection
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus


# ======================================================================
# Mock-mode selection (backward compat)
# ======================================================================
class TestMockSelectionBackwardCompat:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)

    def test_get_current_selection_empty_initially(self):
        assert self.adapter.get_current_selection() == []

    def test_get_current_selection_after_set(self):
        self.model.set_selection(["asm-001"])
        snaps = self.adapter.get_current_selection()
        assert len(snaps) == 1
        assert snaps[0].position == "PG5/1"

    def test_describe_current_selection_mock(self):
        self.model.set_selection(["asm-001", "asm-002"])
        desc = self.adapter.describe_current_selection()
        assert desc["count"] == 2
        assert desc["assembly_count"] == 2
        assert "PG5/1" in desc["resolved_positions"]
        assert "CL_12/1" in desc["resolved_positions"]
        assert desc["is_mock"] is True

    def test_describe_current_selection_empty(self):
        desc = self.adapter.describe_current_selection()
        assert desc["count"] == 0
        assert desc["assembly_count"] == 0
        assert desc["resolved_positions"] == []


# ======================================================================
# resolve_selection_to_assemblies — scenarios with mocked types
# ======================================================================
class TestResolveSelectionScenarios:
    """
    Each test patches the _import_assembly_type and _import_part_type
    functions so isinstance() works on plain Python classes.
    """

    def setup_method(self) -> None:
        # Build simple Python stand-ins for Tekla Assembly and Part types
        class FakeAssembly:
            def __init__(self, ident: str, pos: str):
                self._ident = ident
                self._pos = pos
                # GetReportField returns (success, value) tuple
                self._report = {"ASSEMBLY_POS": (True, pos)}
                # Identifier property
                class _Ident:
                    def __init__(self, s):
                        self.s = s
                    def ToString(self):
                        return self.s
                self.Identifier = _Ident(ident)
                self.Name = pos

            def GetReportField(self, field):
                return self._report.get(field, (False, ""))

        class FakePart:
            def __init__(self, ident: str, parent_assembly=None):
                self._ident = ident
                self._parent_assembly = parent_assembly
                self._report = {}

            def GetAssembly(self):
                return self._parent_assembly

            def GetReportField(self, field):
                return self._report.get(field, (False, ""))

        self.FakeAssembly = FakeAssembly
        self.FakePart = FakePart

    def _patch_types(self, asm_type, part_type):
        """Patch model_query's type importers to return our fake types."""
        return [
            patch("tekla.model_query._import_assembly_type", return_value=asm_type),
            patch("tekla.model_query._import_part_type", return_value=part_type),
        ]

    def test_directly_selected_assembly(self):
        """Scenario: user selects an Assembly directly."""
        asm = self.FakeAssembly("ID-1", "PG5/1")
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        for p in patches:
            p.start()
        try:
            from tekla import model_query
            result = model_query.resolve_selection_to_assemblies([asm])
        finally:
            for p in patches:
                p.stop()
        assert len(result) == 1
        assert model_query.get_assembly_position(result[0]) == "PG5/1"

    def test_selected_main_part_resolves_to_assembly(self):
        """Scenario: user selects a Part (main) — should find its assembly."""
        asm = self.FakeAssembly("ID-A", "PG5/1")
        part = self.FakePart("P-1", parent_assembly=asm)
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        for p in patches:
            p.start()
        try:
            from tekla import model_query
            result = model_query.resolve_selection_to_assemblies([part])
        finally:
            for p in patches:
                p.stop()
        assert len(result) == 1
        assert model_query.get_assembly_position(result[0]) == "PG5/1"

    def test_selected_secondary_part_resolves_to_assembly(self):
        """Scenario: user selects a secondary Part — should find parent assembly."""
        # Same as main part — GetAssembly() works the same way
        asm = self.FakeAssembly("ID-A", "CL_12/1")
        secondary_part = self.FakePart("P-2", parent_assembly=asm)
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        for p in patches:
            p.start()
        try:
            from tekla import model_query
            result = model_query.resolve_selection_to_assemblies([secondary_part])
        finally:
            for p in patches:
                p.stop()
        assert len(result) == 1
        assert model_query.get_assembly_position(result[0]) == "CL_12/1"

    def test_multiple_parts_same_assembly_returns_one(self):
        """Scenario: user selects 3 parts from the same assembly → 1 assembly."""
        asm = self.FakeAssembly("ID-A", "PG5/1")
        p1 = self.FakePart("P-1", parent_assembly=asm)
        p2 = self.FakePart("P-2", parent_assembly=asm)
        p3 = self.FakePart("P-3", parent_assembly=asm)
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        for p in patches:
            p.start()
        try:
            from tekla import model_query
            result = model_query.resolve_selection_to_assemblies([p1, p2, p3])
        finally:
            for p in patches:
                p.stop()
        assert len(result) == 1  # de-duplicated

    def test_multiple_assemblies_returned(self):
        """Scenario: user selects 3 different assemblies → 3 returned."""
        asm1 = self.FakeAssembly("ID-1", "PG5/1")
        asm2 = self.FakeAssembly("ID-2", "CL_12/1")
        asm3 = self.FakeAssembly("ID-3", "RF_8/1")
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        for p in patches:
            p.start()
        try:
            from tekla import model_query
            result = model_query.resolve_selection_to_assemblies([asm1, asm2, asm3])
        finally:
            for p in patches:
                p.stop()
        assert len(result) == 3
        positions = sorted(model_query.get_assembly_position(a) for a in result)
        assert positions == ["CL_12/1", "PG5/1", "RF_8/1"]

    def test_mixed_assembly_and_part_selection(self):
        """Scenario: user selects 1 assembly + 1 part from another assembly."""
        asm1 = self.FakeAssembly("ID-1", "PG5/1")
        asm2 = self.FakeAssembly("ID-2", "CL_12/1")
        part_from_asm2 = self.FakePart("P-1", parent_assembly=asm2)
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        for p in patches:
            p.start()
        try:
            from tekla import model_query
            result = model_query.resolve_selection_to_assemblies([asm1, part_from_asm2])
        finally:
            for p in patches:
                p.stop()
        assert len(result) == 2

    def test_unknown_object_type_skipped(self):
        """Scenario: selection contains a non-Assembly, non-Part object → skipped."""
        asm = self.FakeAssembly("ID-1", "PG5/1")
        # An object that's neither Assembly nor Part
        unknown_obj = MagicMock()
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        # Also patch _find_parent_assembly_from_other to return None
        with patch("tekla.model_query._find_parent_assembly_from_other", return_value=None):
            for p in patches:
                p.start()
            try:
                from tekla import model_query
                result = model_query.resolve_selection_to_assemblies([asm, unknown_obj])
            finally:
                for p in patches:
                    p.stop()
        # Only the assembly should be returned
        assert len(result) == 1
        assert model_query.get_assembly_position(result[0]) == "PG5/1"

    def test_part_with_no_parent_assembly_skipped(self):
        """Scenario: a Part whose GetAssembly() returns None → skipped."""
        orphan_part = self.FakePart("P-1", parent_assembly=None)
        patches = self._patch_types(self.FakeAssembly, self.FakePart)
        # Patch all fallback strategies to return None
        with patch("tekla.model_query._fetch_assembly_by_report_field", return_value=None), \
             patch("tekla.model_query._fetch_assembly_by_pos", return_value=None):
            for p in patches:
                p.start()
            try:
                from tekla import model_query
                result = model_query.resolve_selection_to_assemblies([orphan_part])
            finally:
                for p in patches:
                    p.stop()
        assert result == []


# ======================================================================
# _find_parent_assembly fallback strategies
# ======================================================================
class TestFindParentAssemblyStrategies:
    def setup_method(self) -> None:
        class FakeAssembly:
            def __init__(self, ident, pos):
                self._ident = ident
                self._pos = pos
                class _Ident:
                    def __init__(self, s):
                        self.s = s
                    def ToString(self):
                        return self.s
                self.Identifier = _Ident(ident)
                self.Name = pos
            def GetReportField(self, field):
                return (True, self._pos) if field == "ASSEMBLY_POS" else (False, "")
            def GetMainPart(self):
                return MagicMock()

        class FakePart:
            def __init__(self):
                self._report = {}
            def GetAssembly(self):
                return None  # Force fallback
            def GetReportField(self, field):
                return self._report.get(field, (False, ""))

        self.FakeAssembly = FakeAssembly
        self.FakePart = FakePart

    def test_strategy_1_direct_get_assembly(self):
        """When GetAssembly() returns an Assembly, use it directly."""
        asm = self.FakeAssembly("ID-1", "PG5/1")

        class FakePartWithAsm:
            def GetAssembly(self):
                return asm
            def GetReportField(self, field):
                return (False, "")

        part = FakePartWithAsm()

        with patch("tekla.model_query._import_assembly_type", return_value=self.FakeAssembly), \
             patch("tekla.model_query._import_part_type", return_value=self.FakePart):
            from tekla import model_query
            result = model_query._find_parent_assembly(part)
        assert result is asm

    def test_strategy_2_assembly_id_report_field(self):
        """When GetAssembly() fails, fall back to ASSEMBLY.ID report field."""
        part = self.FakePart()
        asm = self.FakeAssembly("ID-99", "PG5/1")

        with patch("tekla.model_query._import_assembly_type", return_value=self.FakeAssembly), \
             patch("tekla.model_query._import_part_type", return_value=self.FakePart), \
             patch("tekla.model_query._fetch_assembly_by_report_field", return_value=asm) as mock_fetch:
            from tekla import model_query
            result = model_query._find_parent_assembly(part)
            # Verify fallback was called with the right field name
            mock_fetch.assert_called_once_with(part, "ASSEMBLY.ID")
        assert result is asm

    def test_strategy_3_assembly_pos_fallback(self):
        """When ASSEMBLY.ID fails, fall back to ASSEMBLY_POS scan."""
        part = self.FakePart()
        asm = self.FakeAssembly("ID-99", "PG5/1")

        with patch("tekla.model_query._import_assembly_type", return_value=self.FakeAssembly), \
             patch("tekla.model_query._import_part_type", return_value=self.FakePart), \
             patch("tekla.model_query._fetch_assembly_by_report_field", return_value=None), \
             patch("tekla.model_query._fetch_assembly_by_pos", return_value=asm) as mock_pos:
            from tekla import model_query
            result = model_query._find_parent_assembly(part)
            mock_pos.assert_called_once_with(part)
        assert result is asm

    def test_all_strategies_fail_returns_none(self):
        """When all strategies fail, return None."""
        part = self.FakePart()

        with patch("tekla.model_query._import_assembly_type", return_value=self.FakeAssembly), \
             patch("tekla.model_query._import_part_type", return_value=self.FakePart), \
             patch("tekla.model_query._fetch_assembly_by_report_field", return_value=None), \
             patch("tekla.model_query._fetch_assembly_by_pos", return_value=None):
            from tekla import model_query
            result = model_query._find_parent_assembly(part)
        assert result is None


# ======================================================================
# describe_selection
# ======================================================================
class TestDescribeSelection:
    def test_describe_empty_selection(self):
        from tekla import model_query
        with patch("tekla.model_query.resolve_selection_to_assemblies", return_value=[]):
            desc = model_query.describe_selection([])
        assert desc["count"] == 0
        assert desc["assembly_count"] == 0
        assert desc["type_counts"] == {}

    def test_describe_counts_types(self):
        from tekla import model_query

        # Create objects with distinct types
        class Widget: pass
        class Gadget: pass
        objs = [Widget(), Widget(), Gadget()]

        with patch("tekla.model_query.resolve_selection_to_assemblies", return_value=[]):
            desc = model_query.describe_selection(objs)
        assert desc["count"] == 3
        assert desc["type_counts"].get("Widget") == 2
        assert desc["type_counts"].get("Gadget") == 1

    def test_describe_resolved_positions(self):
        from tekla import model_query

        asm1 = MagicMock()
        asm2 = MagicMock()

        with patch("tekla.model_query.resolve_selection_to_assemblies", return_value=[asm1, asm2]), \
             patch("tekla.model_query.get_assembly_position", side_effect=["PG5/1", "CL_12/1"]):
            desc = model_query.describe_selection([asm1, asm2])
        assert desc["assembly_count"] == 2
        assert "PG5/1" in desc["resolved_positions"]
        assert "CL_12/1" in desc["resolved_positions"]


# ======================================================================
# TeklaAdapter.describe_current_selection (real Tekla path)
# ======================================================================
class TestAdapterDescribeSelectionReal:
    def setup_method(self) -> None:
        self.conn = TeklaConnection()
        self.conn._model = MagicMock()  # not a MockTeklaModel
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = False
        self.adapter = TeklaAdapter(self.conn)

    def test_describe_uses_model_query(self):
        fake_desc = {
            "count": 5,
            "type_counts": {"Part": 3, "BoltGroup": 2},
            "assembly_count": 2,
            "resolved_positions": ["PG5/1", "CL_12/1"],
            "skipped_count": 3,
            "error": "",
        }
        with patch("tekla.model_query.enumerate_selected_objects", return_value=[MagicMock()]), \
             patch("tekla.model_query.describe_selection", return_value=fake_desc):
            result = self.adapter.describe_current_selection()
        assert result["count"] == 5
        assert result["assembly_count"] == 2
        assert result["resolved_positions"] == ["PG5/1", "CL_12/1"]

    def test_describe_returns_empty_when_no_selection(self):
        with patch("tekla.model_query.enumerate_selected_objects", return_value=[]), \
             patch("tekla.model_query.describe_selection", return_value={
                 "count": 0, "type_counts": {}, "assembly_count": 0,
                 "resolved_positions": [], "skipped_count": 0, "error": "",
             }):
            result = self.adapter.describe_current_selection()
        assert result["count"] == 0
        assert result["assembly_count"] == 0


# ======================================================================
# GUI: DiagnosticsView constructable
# ======================================================================
class TestDiagnosticsViewConstruct:
    def setup_method(self) -> None:
        from PySide6.QtWidgets import QApplication
        import sys
        self.app = QApplication.instance() or QApplication(sys.argv)
        self.conn = TeklaConnection()
        self.conn._model = MockTeklaModel()
        self.conn._info.is_mock = True

    def test_view_constructs(self):
        from gui.diagnostics_view import DiagnosticsView
        view = DiagnosticsView(self.conn)
        assert view is not None
        # Should have KPI cards
        assert hasattr(view, "card_connected")
        assert hasattr(view, "card_assemblies")
        assert hasattr(view, "card_sel_count")
        # Should have action buttons
        assert hasattr(view, "run_diag_btn")
        assert hasattr(view, "refresh_sel_btn")
        view.deleteLater()


# ======================================================================
# GUI: main window has Diagnostics nav item
# ======================================================================
class TestMainWindowDiagnosticsNav:
    def setup_method(self) -> None:
        from PySide6.QtWidgets import QApplication
        import sys
        self.app = QApplication.instance() or QApplication(sys.argv)

    def test_diagnostics_in_nav_items(self):
        from gui.main_window import NAV_ITEMS
        labels = [label for _, label in NAV_ITEMS]
        assert "Diagnostics" in labels

    def test_diagnostics_page_in_stack(self):
        # We can't fully instantiate MainWindow without a Tekla connection,
        # but we can verify NAV_ITEMS includes Diagnostics
        from gui.main_window import NAV_ITEMS
        labels = [label for _, label in NAV_ITEMS]
        assert "Diagnostics" in labels
        # Verify the order — Diagnostics should come after Assembly Analyzer
        diag_idx = labels.index("Diagnostics")
        analyzer_idx = labels.index("Assembly Analyzer")
        assert diag_idx > analyzer_idx
