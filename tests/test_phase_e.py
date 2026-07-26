"""
Phase E tests - Real Drawing API + Drawing Manager.

Tests cover:
    1. drawing_api module API surface
    2. DrawingManager.open_or_create (mock + real paths)
    3. DrawingManager.apply_plan
    4. DrawingManager.add_views
    5. DrawingManager.commit
    6. DrawingAction / DrawingHandle dataclasses
    7. DrawingBuilder._apply_to_tekla integration
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.drawing_builder import DrawingBuilder, DrawingBuildResult
from core.drawing_planner import DrawingPlan, DrawingPlanner, PlannedView
from tekla import drawing_api
from tekla.drawing_manager import DrawingAction, DrawingHandle, DrawingManager
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus


# ======================================================================
# drawing_api module API surface
# ======================================================================
class TestDrawingApiSurface:
    def test_module_has_all_functions(self):
        expected = [
            "get_drawing_handler",
            "list_all_drawings",
            "get_assembly_drawings",
            "find_drawing_for_assembly",
            "create_assembly_drawing",
            "create_assembly_drawing_by_identifier",
            "open_drawing",
            "close_drawing",
            "get_active_drawing",
            "commit_changes",
            "set_paper_size",
            "set_scale",
            "set_title",
            "set_template",
            "list_views",
            "add_front_view",
            "add_top_view",
            "add_side_view",
            "run_drawing_diagnostics",
        ]
        for name in expected:
            assert hasattr(drawing_api, name), f"drawing_api missing: {name}"
            assert callable(getattr(drawing_api, name))


# ======================================================================
# DrawingAction / DrawingHandle dataclasses
# ======================================================================
class TestDrawingHandle:
    def test_action_values(self):
        assert DrawingAction.CREATED_NEW == "created_new"
        assert DrawingAction.OPENED_EXISTING == "opened_existing"
        assert DrawingAction.UPDATED_EXISTING == "updated_existing"
        assert DrawingAction.FAILED == "failed"
        assert DrawingAction.SKIPPED == "skipped"

    def test_handle_defaults(self):
        h = DrawingHandle(action=DrawingAction.SKIPPED)
        assert h.drawing is None
        assert h.drawing_mark == ""
        assert h.views_added == []
        assert h.properties_applied == {}
        assert h.succeeded is False  # SKIPPED is not a success

    def test_handle_succeeded_for_created(self):
        h = DrawingHandle(action=DrawingAction.CREATED_NEW, drawing_mark="PG5/1")
        assert h.succeeded is True

    def test_handle_succeeded_for_opened(self):
        h = DrawingHandle(action=DrawingAction.OPENED_EXISTING, drawing=MagicMock())
        assert h.succeeded is True

    def test_handle_failed(self):
        h = DrawingHandle(action=DrawingAction.FAILED, error="boom")
        assert h.succeeded is False
        assert h.error == "boom"

    def test_handle_mock(self):
        h = DrawingHandle(
            action=DrawingAction.SKIPPED,
            is_mock=True,
            error="Drawing creation skipped in mock mode",
        )
        assert h.is_mock is True
        assert h.succeeded is False


# ======================================================================
# DrawingManager — mock mode (no live Tekla)
# ======================================================================
class TestDrawingManagerMockMode:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.manager = DrawingManager(adapter=self.adapter)

    def test_is_mock_true(self):
        assert self.manager.is_mock is True

    def test_open_or_create_returns_skipped_in_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        handle = self.manager.open_or_create(snap)
        assert handle.action == DrawingAction.SKIPPED
        assert handle.is_mock is True
        assert handle.drawing_mark == "PG5/1"
        assert "mock" in handle.error.lower()

    def test_apply_plan_skipped_in_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        handle = self.manager.open_or_create(snap)
        # Build a minimal plan
        plan = DrawingPlan(
            assembly_position="PG5/1",
            assembly_name="PG5/1",
            assembly_type="PLATE_GIRDER",
            overall_length_mm=12000.0,
            overall_width_mm=800.0,
            overall_height_mm=1500.0,
            part_count=24,
            bolt_count=19,
            stiffener_count=8,
            plate_count=12,
            has_unknown_parts=False,
            profile_name="plate_girder",
            paper_size="A3",
            scale="1:20",
        )
        results = self.manager.apply_plan(handle, plan)
        assert results == {"skipped": True}

    def test_add_views_skipped_in_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        handle = self.manager.open_or_create(snap)
        plan = DrawingPlan(
            assembly_position="PG5/1",
            assembly_name="PG5/1",
            assembly_type="PLATE_GIRDER",
            overall_length_mm=12000.0,
            overall_width_mm=800.0,
            overall_height_mm=1500.0,
            part_count=24,
            bolt_count=19,
            stiffener_count=8,
            plate_count=12,
            has_unknown_parts=False,
            profile_name="plate_girder",
        )
        added = self.manager.add_views(handle, snap, plan)
        assert added == []

    def test_commit_skipped_in_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        handle = self.manager.open_or_create(snap)
        ok = self.manager.commit(handle)
        assert ok is True  # mock commit returns True

    def test_diagnostics_in_mock(self):
        result = self.manager.run_drawing_diagnostics()
        assert result["is_mock"] is True
        assert result["total_drawings"] == 0


# ======================================================================
# DrawingManager — real Tekla path with mocked drawing_api
# ======================================================================
class TestDrawingManagerRealPath:
    def setup_method(self) -> None:
        self.conn = TeklaConnection()
        # Pretend we have a real (non-mock) connection
        self.conn._model = MagicMock()  # not a MockTeklaModel
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._info.is_mock = False
        self.adapter = TeklaAdapter(self.conn)
        self.manager = DrawingManager(adapter=self.adapter)

    def test_open_or_create_finds_existing(self):
        """When find_drawing_for_assembly returns a drawing, action is OPENED_EXISTING."""
        snap = AssemblySnapshot(
            identifier="ID-1",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),  # has a raw assembly
        )

        fake_drawing = MagicMock()
        with patch("tekla.drawing_api.find_drawing_for_assembly", return_value=fake_drawing), \
             patch("tekla.drawing_api.open_drawing", return_value=True):
            handle = self.manager.open_or_create(snap)

        assert handle.action == DrawingAction.OPENED_EXISTING
        assert handle.drawing is fake_drawing
        assert handle.drawing_mark == "PG5/1"
        assert handle.succeeded is True

    def test_open_or_create_creates_new(self):
        """When no existing drawing, create a new one."""
        snap = AssemblySnapshot(
            identifier="ID-1",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),  # has a raw assembly
        )

        fake_new_drawing = MagicMock()
        with patch("tekla.drawing_api.find_drawing_for_assembly", return_value=None), \
             patch("tekla.drawing_api.create_assembly_drawing", return_value=fake_new_drawing), \
             patch("tekla.drawing_api.open_drawing", return_value=True):
            handle = self.manager.open_or_create(snap)

        assert handle.action == DrawingAction.CREATED_NEW
        assert handle.drawing is fake_new_drawing
        assert handle.succeeded is True

    def test_open_or_create_create_disabled(self):
        """When create_if_missing=False and no existing, action is FAILED."""
        snap = AssemblySnapshot(
            identifier="ID-1",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )

        with patch("tekla.drawing_api.find_drawing_for_assembly", return_value=None):
            handle = self.manager.open_or_create(snap, create_if_missing=False)

        assert handle.action == DrawingAction.FAILED
        assert handle.succeeded is False
        assert "create_if_missing" in handle.error

    def test_open_or_create_create_fails(self):
        """When create returns None, action is FAILED."""
        snap = AssemblySnapshot(
            identifier="ID-1",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )

        with patch("tekla.drawing_api.find_drawing_for_assembly", return_value=None), \
             patch("tekla.drawing_api.create_assembly_drawing", return_value=None):
            handle = self.manager.open_or_create(snap)

        assert handle.action == DrawingAction.FAILED
        assert "None" in handle.error or "returned" in handle.error.lower()

    def test_open_or_create_no_raw_no_identifier(self):
        """When snapshot has no raw and no identifier, fails."""
        snap = AssemblySnapshot(
            identifier="",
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

        with patch("tekla.drawing_api.find_drawing_for_assembly", return_value=None):
            handle = self.manager.open_or_create(snap)

        assert handle.action == DrawingAction.FAILED

    def test_apply_plan_applies_properties(self):
        """apply_plan should call set_paper_size, set_scale, set_title, set_template."""
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )

        # Build a minimal plan with title_block enabled
        from core.drawing_planner import TitleBlockPlan
        plan = DrawingPlan(
            assembly_position="PG5/1",
            assembly_name="PG5/1",
            assembly_type="PLATE_GIRDER",
            overall_length_mm=12000.0,
            overall_width_mm=800.0,
            overall_height_mm=1500.0,
            part_count=24,
            bolt_count=19,
            stiffener_count=8,
            plate_count=12,
            has_unknown_parts=False,
            profile_name="plate_girder",
            paper_size="A3",
            scale="1:20",
            title_block=TitleBlockPlan(
                enabled=True,
                drawing_title="Plate Girder Assembly",
            ),
        )

        with patch("tekla.drawing_api.set_paper_size", return_value=True) as mock_paper, \
             patch("tekla.drawing_api.set_scale", return_value=True) as mock_scale, \
             patch("tekla.drawing_api.set_title", return_value=True) as mock_title, \
             patch("tekla.drawing_api.set_template", return_value=True) as mock_template, \
             patch("core.config.get_config_manager") as mock_cfg:
            mock_cfg.return_value.get.return_value = "templates/assembly_template.tpl"
            results = self.manager.apply_plan(handle, plan)

        assert results["paper_size"] is True
        assert results["scale"] is True
        assert results["title"] is True
        assert results["template"] is True
        mock_paper.assert_called_once()
        mock_scale.assert_called_once()
        mock_title.assert_called_once()
        mock_template.assert_called_once()

    def test_add_views_adds_front_top_side(self):
        """add_views should call add_front_view, add_top_view, add_side_view."""
        from core.drawing_planner import PlannedView
        snap = AssemblySnapshot(
            identifier="ID-1",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )

        plan = DrawingPlan(
            assembly_position="PG5/1",
            assembly_name="PG5/1",
            assembly_type="PLATE_GIRDER",
            overall_length_mm=12000.0,
            overall_width_mm=800.0,
            overall_height_mm=1500.0,
            part_count=24,
            bolt_count=19,
            stiffener_count=8,
            plate_count=12,
            has_unknown_parts=False,
            profile_name="plate_girder",
            scale="1:20",
            views=[
                PlannedView(name="FRONT", view_kind="main", view_direction="FRONT", label="FRONT"),
                PlannedView(name="TOP", view_kind="main", view_direction="TOP", label="TOP"),
                PlannedView(name="SIDE", view_kind="main", view_direction="SIDE", label="SIDE"),
            ],
        )

        fake_view = MagicMock()
        with patch("tekla.drawing_api.add_front_view", return_value=fake_view) as mock_front, \
             patch("tekla.drawing_api.add_top_view", return_value=fake_view) as mock_top, \
             patch("tekla.drawing_api.add_side_view", return_value=fake_view) as mock_side:
            added = self.manager.add_views(handle, snap, plan)

        assert "FRONT" in added
        assert "TOP" in added
        assert "SIDE" in added
        mock_front.assert_called_once()
        mock_top.assert_called_once()
        mock_side.assert_called_once()

    def test_commit_calls_drawing_api_commit(self):
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )
        with patch("tekla.drawing_api.commit_changes", return_value=True) as mock_commit:
            ok = self.manager.commit(handle)
        assert ok is True
        mock_commit.assert_called_once_with(handle.drawing)

    def test_commit_fails(self):
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )
        with patch("tekla.drawing_api.commit_changes", return_value=False):
            ok = self.manager.commit(handle)
        assert ok is False


# ======================================================================
# DrawingBuilder integration with DrawingManager
# ======================================================================
class TestDrawingBuilderIntegration:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_run_in_mock_does_not_call_drawing_manager(self):
        """In mock mode, _apply_to_tekla should not be called."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        with patch.object(self.builder, "_apply_to_tekla") as mock_apply:
            result = self.builder.run(snap, apply_to_tekla=True)
        # In mock mode, _is_live() returns False, so _apply_to_tekla is not called
        mock_apply.assert_not_called()
        assert result.succeeded is True

    def test_run_in_real_mode_calls_drawing_manager(self):
        """In real mode, _apply_to_tekla should be called and return drawing mark."""
        # Switch to non-mock — must set BOTH status and is_mock
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._model = MagicMock()  # not a MockTeklaModel

        snap = AssemblySnapshot(
            identifier="ID-1",
            position="PG5/1",
            name="PG5/1",
            prefix="PG",
            number=5,
            assembly_type="PLATE_GIRDER",
            part_count=10,
            bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )

        # Mock the analyzer so we don't need a real raw object
        with patch.object(self.builder.analyzer, "analyze", return_value=MagicMock(
            overall_length_mm=1000.0,
            overall_width_mm=100.0,
            overall_height_mm=100.0,
            part_count=10,
            bolt_count=5,
            stiffener_count=2,
            plate_count=4,
            has_unknown_parts=False,
            main_part=None,
            secondary_parts=[],
            profile_summary={},
            material_summary={},
            bolt_groups=[],
            part_classification=None,
        )), patch.object(self.builder, "_apply_to_tekla", return_value="PG5/1") as mock_apply:
            result = self.builder.run(snap, apply_to_tekla=True)

        mock_apply.assert_called_once()
        assert result.tekla_drawing_id == "PG5/1"
        assert result.succeeded is True


# ======================================================================
# drawing_api — error handling
# ======================================================================
class TestDrawingApiErrorHandling:
    def test_list_all_drawings_handles_exception(self):
        """list_all_drawings should return [] on exception, not raise."""
        with patch("tekla.drawing_api.get_drawing_handler", side_effect=Exception("boom")):
            result = drawing_api.list_all_drawings()
        assert result == []

    def test_find_drawing_for_assembly_returns_none_on_exception(self):
        with patch("tekla.drawing_api.get_assembly_drawings", side_effect=Exception("boom")):
            result = drawing_api.find_drawing_for_assembly("PG5/1")
        assert result is None

    def test_create_assembly_drawing_returns_none_on_exception(self):
        with patch("tekla.drawing_api.get_drawing_handler", side_effect=Exception("boom")):
            result = drawing_api.create_assembly_drawing(MagicMock())
        assert result is None

    def test_open_drawing_returns_false_on_exception(self):
        with patch("tekla.drawing_api.get_drawing_handler", side_effect=Exception("boom")):
            result = drawing_api.open_drawing(MagicMock())
        assert result is False

    def test_set_paper_size_returns_false_on_exception(self):
        with patch("tekla.drawing_api._import_paper_size", side_effect=Exception("boom")):
            result = drawing_api.set_paper_size(MagicMock(), "A3")
        assert result is False

    def test_run_drawing_diagnostics_returns_error_dict_on_exception(self):
        with patch("tekla.drawing_api.list_all_drawings", side_effect=Exception("boom")):
            result = drawing_api.run_drawing_diagnostics()
        assert "error" in result


# ======================================================================
# DrawingManager run_drawing_diagnostics
# ======================================================================
class TestDrawingDiagnostics:
    def test_mock_diagnostics(self):
        model = MockTeklaModel()
        conn = TeklaConnection()
        conn._model = model
        conn._info.is_mock = True
        adapter = TeklaAdapter(conn)
        manager = DrawingManager(adapter=adapter)
        result = manager.run_drawing_diagnostics()
        assert result["is_mock"] is True
        assert result["total_drawings"] == 0

    def test_real_diagnostics_delegates_to_api(self):
        conn = TeklaConnection()
        conn._model = MagicMock()
        conn._info.is_mock = False
        adapter = TeklaAdapter(conn)
        manager = DrawingManager(adapter=adapter)

        fake_diag = {
            "total_drawings": 10,
            "assembly_drawings": 7,
            "single_part_drawings": 3,
            "general_arrangement_drawings": 0,
            "multi_drawings": 0,
            "other_drawings": 0,
            "active_drawing": "PG5/1",
            "error": "",
        }
        with patch("tekla.drawing_api.run_drawing_diagnostics", return_value=fake_diag):
            result = manager.run_drawing_diagnostics()
        assert result["total_drawings"] == 10
        assert result["assembly_drawings"] == 7
        assert result["active_drawing"] == "PG5/1"
