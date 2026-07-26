"""
Phase H tests - Layout Optimization + Validation (real).

Tests cover:
    1. get_annotation_positions
    2. detect_collisions (rectangle overlap logic)
    3. reposition_annotation
    4. optimize_layout (iterative collision resolution)
    5. validate_drawing (has_views, has_dims, has_marks, no_collisions)
    6. DrawingManager.optimize_layout / validate_drawing
    7. DrawingBuilder 12-step pipeline
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.drawing_builder import DrawingBuilder
from tekla import annotation_api
from tekla.drawing_manager import DrawingAction, DrawingHandle, DrawingManager
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus


# ======================================================================
# annotation_api — new functions exist
# ======================================================================
class TestAnnotationApiNewFunctions:
    def test_new_functions_exist(self):
        for name in [
            "get_annotation_positions",
            "detect_collisions",
            "reposition_annotation",
            "optimize_layout",
            "validate_drawing",
        ]:
            assert hasattr(annotation_api, name), f"Missing: {name}"
            assert callable(getattr(annotation_api, name))


# ======================================================================
# detect_collisions — pure rectangle overlap logic
# ======================================================================
class TestDetectCollisions:
    def test_no_collisions_with_empty_list(self):
        assert annotation_api.detect_collisions([]) == []

    def test_no_collision_with_single_annotation(self):
        ann = [{"x": 0, "y": 0, "width": 10, "height": 10}]
        assert annotation_api.detect_collisions(ann) == []

    def test_no_collision_with_separated_annotations(self):
        anns = [
            {"x": 0, "y": 0, "width": 10, "height": 10},
            {"x": 50, "y": 50, "width": 10, "height": 10},
        ]
        assert annotation_api.detect_collisions(anns) == []

    def test_detects_full_overlap(self):
        anns = [
            {"x": 0, "y": 0, "width": 10, "height": 10},
            {"x": 0, "y": 0, "width": 10, "height": 10},
        ]
        collisions = annotation_api.detect_collisions(anns)
        assert len(collisions) == 1
        assert collisions[0]["overlap_area"] == 100.0  # 10 × 10

    def test_detects_partial_overlap(self):
        anns = [
            {"x": 0, "y": 0, "width": 10, "height": 10},
            {"x": 5, "y": 5, "width": 10, "height": 10},
        ]
        collisions = annotation_api.detect_collisions(anns)
        assert len(collisions) == 1
        assert collisions[0]["overlap_area"] == 25.0  # 5 × 5

    def test_detects_multiple_collisions(self):
        anns = [
            {"x": 0, "y": 0, "width": 10, "height": 10},
            {"x": 5, "y": 0, "width": 10, "height": 10},
            {"x": 0, "y": 5, "width": 10, "height": 10},
        ]
        collisions = annotation_api.detect_collisions(anns)
        # 0-1 overlap, 0-2 overlap, 1-2 overlap → 3 collisions
        assert len(collisions) == 3

    def test_no_collision_edge_touching(self):
        """Annotations that just touch at an edge should NOT collide."""
        anns = [
            {"x": 0, "y": 0, "width": 10, "height": 10},
            {"x": 10, "y": 0, "width": 10, "height": 10},  # touches at x=10
        ]
        collisions = annotation_api.detect_collisions(anns)
        assert len(collisions) == 0  # touching != overlapping


# ======================================================================
# reposition_annotation
# ======================================================================
class TestRepositionAnnotation:
    def test_reposition_returns_true_on_success(self):
        """reposition_annotation should return True when Point import succeeds."""
        fake_annotation = MagicMock()
        # Mock the Tekla Point import
        with patch.dict("sys.modules", {
            "Tekla.Structures.Geometry3d": MagicMock(Point=MagicMock()),
        }):
            result = annotation_api.reposition_annotation(fake_annotation, 100.0, 200.0)
        assert result is True

    def test_reposition_returns_false_on_failure(self):
        """reposition_annotation should return False when called with None."""
        result = annotation_api.reposition_annotation(None, 100.0, 200.0)
        assert result is False


# ======================================================================
# optimize_layout
# ======================================================================
class TestOptimizeLayout:
    def test_optimize_layout_with_no_collisions(self):
        """If there are no collisions, optimize_layout should return 0 found."""
        fake_drawing = MagicMock()
        with patch.object(annotation_api, "get_annotation_positions", return_value=[]), \
             patch.object(annotation_api, "detect_collisions", return_value=[]):
            report = annotation_api.optimize_layout(fake_drawing, max_iterations=3)
        assert report["collisions_found"] == 0
        assert report["remaining_collisions"] == 0

    def test_optimize_layout_with_collisions(self):
        """If there are collisions, optimize_layout should try to resolve them."""
        fake_drawing = MagicMock()
        fake_obj = MagicMock()

        # Simulate: first iteration finds 1 collision, second finds 0, final finds 0
        call_count = [0]
        def mock_get_positions(*args):
            call_count[0] += 1
            if call_count[0] == 1:
                return [
                    {"x": 0, "y": 0, "width": 10, "height": 10, "object": fake_obj},
                    {"x": 5, "y": 0, "width": 10, "height": 10, "object": fake_obj},
                ]
            return []  # after repositioning, no collisions

        # detect_collisions is called: iteration 1, iteration 2 (empty), final check
        with patch.object(annotation_api, "get_annotation_positions", side_effect=mock_get_positions), \
             patch.object(annotation_api, "detect_collisions", side_effect=[
                 [{"a": {}, "b": {"x": 5, "y": 0, "width": 10, "height": 10, "object": fake_obj}, "overlap_area": 50}],
                 [],  # iteration 2
                 [],  # final check
             ]), \
             patch.object(annotation_api, "reposition_annotation", return_value=True):
            report = annotation_api.optimize_layout(fake_drawing, max_iterations=3)
        assert report["collisions_found"] >= 1
        assert report["collisions_resolved"] >= 1

    def test_optimize_layout_respects_max_iterations(self):
        """Should not exceed max_iterations."""
        fake_drawing = MagicMock()
        fake_obj = MagicMock()
        collision_list = [{"a": {}, "b": {"x": 5, "y": 0, "width": 10, "height": 10, "object": fake_obj}, "overlap_area": 50}]

        with patch.object(annotation_api, "get_annotation_positions", return_value=[
            {"x": 0, "y": 0, "width": 10, "height": 10, "object": fake_obj},
            {"x": 5, "y": 0, "width": 10, "height": 10, "object": fake_obj},
        ]), \
             patch.object(annotation_api, "detect_collisions", return_value=collision_list), \
             patch.object(annotation_api, "reposition_annotation", return_value=False):  # can't resolve
            report = annotation_api.optimize_layout(fake_drawing, max_iterations=2)
        assert report["iterations"] <= 2


# ======================================================================
# validate_drawing
# ======================================================================
class TestValidateDrawing:
    def test_validate_drawing_passes_with_content(self):
        """A drawing with views, dims, marks, and no collisions should pass."""
        fake_drawing = MagicMock()

        with patch("tekla.drawing_api.list_views", return_value=[MagicMock()]), \
             patch.object(annotation_api, "list_dimensions", return_value=[MagicMock()]), \
             patch.object(annotation_api, "list_marks", return_value=[MagicMock()]), \
             patch.object(annotation_api, "get_annotation_positions", return_value=[]), \
             patch.object(annotation_api, "detect_collisions", return_value=[]):
            result = annotation_api.validate_drawing(fake_drawing)

        assert result["valid"] is True
        assert result["view_count"] == 1
        assert result["dimension_count"] == 1
        assert result["mark_count"] == 1
        assert result["collision_count"] == 0

    def test_validate_drawing_fails_without_views(self):
        """A drawing with no views should fail validation."""
        fake_drawing = MagicMock()

        with patch("tekla.drawing_api.list_views", return_value=[]), \
             patch.object(annotation_api, "list_dimensions", return_value=[]), \
             patch.object(annotation_api, "list_marks", return_value=[]), \
             patch.object(annotation_api, "get_annotation_positions", return_value=[]), \
             patch.object(annotation_api, "detect_collisions", return_value=[]):
            result = annotation_api.validate_drawing(fake_drawing)

        assert result["valid"] is False
        assert "Drawing has no views" in result["errors"]
        assert any("no dimensions" in w.lower() for w in result["warnings"])

    def test_validate_drawing_warns_on_collisions(self):
        """A drawing with remaining collisions should warn."""
        fake_drawing = MagicMock()
        fake_collision = {"a": {}, "b": {}, "overlap_area": 50.0}

        with patch("tekla.drawing_api.list_views", return_value=[MagicMock()]), \
             patch.object(annotation_api, "list_dimensions", return_value=[MagicMock()]), \
             patch.object(annotation_api, "list_marks", return_value=[MagicMock()]), \
             patch.object(annotation_api, "get_annotation_positions", return_value=[{"x": 0, "y": 0, "width": 10, "height": 10}]), \
             patch.object(annotation_api, "detect_collisions", return_value=[fake_collision]):
            result = annotation_api.validate_drawing(fake_drawing)

        assert result["valid"] is True  # collisions are warnings, not errors
        assert result["collision_count"] == 1
        assert any("collision" in w.lower() for w in result["warnings"])


# ======================================================================
# DrawingManager — optimize_layout / validate_drawing
# ======================================================================
class TestDrawingManagerPhaseH:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.manager = DrawingManager(adapter=self.adapter)

    def test_optimize_layout_skipped_in_mock(self):
        handle = DrawingHandle(action=DrawingAction.SKIPPED, is_mock=True)
        report = self.manager.optimize_layout(handle)
        assert report.get("skipped") is True
        assert report["collisions_found"] == 0

    def test_validate_drawing_skipped_in_mock(self):
        handle = DrawingHandle(action=DrawingAction.SKIPPED, is_mock=True)
        result = self.manager.validate_drawing(handle)
        assert result.get("skipped") is True
        assert result["valid"] is True

    def test_optimize_layout_real_path(self):
        """In real mode, optimize_layout should call annotation_api."""
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED

        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )

        fake_report = {
            "iterations": 1,
            "collisions_found": 2,
            "collisions_resolved": 2,
            "remaining_collisions": 0,
        }
        with patch("tekla.annotation_api.optimize_layout", return_value=fake_report):
            report = self.manager.optimize_layout(handle, max_iterations=3)

        assert report["collisions_found"] == 2
        assert report["collisions_resolved"] == 2
        assert report["remaining_collisions"] == 0

    def test_validate_drawing_real_path(self):
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED

        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )

        fake_result = {
            "valid": True,
            "checks": [{"name": "has_views", "passed": True, "detail": "3 views"}],
            "warnings": [],
            "errors": [],
            "view_count": 3,
            "dimension_count": 5,
            "mark_count": 6,
            "collision_count": 0,
        }
        with patch("tekla.annotation_api.validate_drawing", return_value=fake_result):
            result = self.manager.validate_drawing(handle)

        assert result["valid"] is True
        assert result["view_count"] == 3
        assert result["dimension_count"] == 5


# ======================================================================
# DrawingBuilder 12-step pipeline
# ======================================================================
class TestDrawingBuilder12StepPipeline:
    def test_pipeline_calls_optimize_and_validate(self):
        """_apply_to_tekla should call optimize_layout and validate_drawing."""
        model = MockTeklaModel()
        conn = TeklaConnection()
        conn._model = model
        conn._info.is_mock = False
        conn._info.status = TeklaStatus.CONNECTED
        builder = DrawingBuilder(connection=conn)

        snap = AssemblySnapshot(
            identifier="ID-1", position="PG5/1", name="PG5/1",
            prefix="PG", number=5, assembly_type="PLATE_GIRDER",
            part_count=10, bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )

        mock_analysis = MagicMock(
            overall_length_mm=1000.0, overall_width_mm=100.0, overall_height_mm=100.0,
            part_count=10, bolt_count=5, stiffener_count=2, plate_count=4,
            has_unknown_parts=False, main_part=None, secondary_parts=[],
            profile_summary={}, material_summary={}, bolt_groups=[],
            part_classification=None,
        )

        with patch.object(builder.analyzer, "analyze", return_value=mock_analysis):
            builder.run(snap, apply_to_tekla=False)

            builder._drawing_manager = MagicMock()
            builder._drawing_manager.open_or_create.return_value = DrawingHandle(
                action=DrawingAction.CREATED_NEW,
                drawing=MagicMock(),
                drawing_mark="PG5/1",
            )
            builder._drawing_manager.apply_plan.return_value = {"paper_size": True}
            builder._drawing_manager.add_views.return_value = ["FRONT"]
            builder._drawing_manager.add_dimensions.return_value = ["Overall Length"]
            builder._drawing_manager.add_marks.return_value = ["WB/1"]
            builder._drawing_manager.add_bolt_dimensions.return_value = ["bolt_dim_0"]
            builder._drawing_manager.add_section_views.return_value = ["A-A"]
            builder._drawing_manager.add_detail_views.return_value = ["Detail A"]
            builder._drawing_manager.optimize_layout.return_value = {
                "collisions_found": 0,
                "collisions_resolved": 0,
                "remaining_collisions": 0,
            }
            builder._drawing_manager.validate_drawing.return_value = {
                "valid": True,
                "checks": [],
                "warnings": [],
                "errors": [],
                "view_count": 3,
                "dimension_count": 5,
                "mark_count": 6,
                "collision_count": 0,
            }
            builder._drawing_manager.commit.return_value = True

            result = builder.run(snap, apply_to_tekla=True)

        # Verify all 12 steps were called
        builder._drawing_manager.open_or_create.assert_called_once()
        builder._drawing_manager.apply_plan.assert_called_once()
        builder._drawing_manager.add_views.assert_called_once()
        builder._drawing_manager.add_dimensions.assert_called_once()
        builder._drawing_manager.add_marks.assert_called_once()
        builder._drawing_manager.add_bolt_dimensions.assert_called_once()
        builder._drawing_manager.add_section_views.assert_called_once()
        builder._drawing_manager.add_detail_views.assert_called_once()
        builder._drawing_manager.optimize_layout.assert_called_once()  # ← NEW
        builder._drawing_manager.validate_drawing.assert_called_once()  # ← NEW
        builder._drawing_manager.commit.assert_called_once()
        assert result.tekla_drawing_id == "PG5/1"
        assert result.succeeded is True
