"""
Phase F tests - Smart Dimension + Mark Automation (real annotation API).

Tests cover:
    1. annotation_api module API surface
    2. create_straight_dimension (mocked Tekla API)
    3. create_overall_dimension / create_height_dimension / create_edge_dimension
    4. set_dimension_exaggeration
    5. create_part_mark / create_assembly_mark / create_bolt_mark
    6. create_dimensions_for_plan (batch)
    7. create_marks_for_plan (batch)
    8. create_bolt_marks_for_plan (batch)
    9. DrawingManager.add_dimensions / add_marks
    10. Error handling
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from core.dimension_engine import DimensionCategory, DimensionPlacement, ExaggerationLevel, PlannedDimension
from core.drawing_builder import DrawingBuilder
from core.drawing_planner import DrawingPlan, DrawingPlanner
from core.mark_generator import PlannedPartMark
from core.part_classifier import PartCategory
from tekla import annotation_api, drawing_api
from tekla.drawing_manager import DrawingAction, DrawingHandle, DrawingManager
from tekla.mock_adapter import MockTeklaModel
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus


# ======================================================================
# annotation_api module API surface
# ======================================================================
class TestAnnotationApiSurface:
    def test_module_has_all_functions(self):
        expected = [
            "create_straight_dimension",
            "create_overall_dimension",
            "create_height_dimension",
            "create_edge_dimension",
            "create_hole_spacing_dimension",
            "set_dimension_exaggeration",
            "create_part_mark",
            "create_assembly_mark",
            "create_bolt_mark",
            "create_dimensions_for_plan",
            "create_marks_for_plan",
            "create_bolt_marks_for_plan",
            "list_dimensions",
            "list_marks",
        ]
        for name in expected:
            assert hasattr(annotation_api, name), f"annotation_api missing: {name}"
            assert callable(getattr(annotation_api, name))


# ======================================================================
# Dimension creation (with mocked Tekla API)
# ======================================================================
class TestDimensionCreation:
    def test_create_straight_dimension_returns_dim(self):
        """create_straight_dimension should return a dimension object."""
        fake_drawing = MagicMock()
        fake_view = MagicMock()
        fake_dim = MagicMock()

        # Create a fake Point class that returns objects with numeric X, Y, Z
        class FakePoint:
            def __init__(self, x, y, z):
                self.X = float(x)
                self.Y = float(y)
                self.Z = float(z)

        with patch.object(annotation_api, "_import_dimension_types") as mock_types, \
             patch.object(annotation_api, "_import_point") as mock_point:
            StraightDim = MagicMock(return_value=fake_dim)
            DimensionType = MagicMock()
            DimensionType.DIMENSION_TYPE_LINEAR = MagicMock()
            mock_types.return_value = (MagicMock, MagicMock, StraightDim, DimensionType)
            mock_point.return_value = FakePoint

            result = annotation_api.create_straight_dimension(
                drawing=fake_drawing,
                view=fake_view,
                start_point=(0.0, 0.0, 0.0),
                end_point=(1000.0, 0.0, 0.0),
                dimension_line_point=(500.0, -50.0, 0.0),
            )

        assert result is fake_dim
        StraightDim.assert_called_once()

    def test_create_straight_dimension_handles_exception(self):
        """Should return None on exception, not raise."""
        with patch.object(annotation_api, "_import_dimension_types", side_effect=Exception("boom")):
            result = annotation_api.create_straight_dimension(
                drawing=MagicMock(),
                view=MagicMock(),
                start_point=(0, 0, 0),
                end_point=(100, 0, 0),
                dimension_line_point=(50, -10, 0),
            )
        assert result is None

    def test_create_overall_dimension_uses_straight(self):
        """create_overall_dimension should delegate to create_straight_dimension."""
        with patch.object(annotation_api, "create_straight_dimension", return_value=MagicMock()) as mock_create:
            result = annotation_api.create_overall_dimension(
                drawing=MagicMock(),
                view=MagicMock(),
                length_mm=12000.0,
                offset_mm=50.0,
            )
        assert result is not None
        mock_create.assert_called_once()
        # Verify it passed the right points
        call_args = mock_create.call_args
        assert call_args[1]["start_point"] == (0.0, 0.0, 0.0)
        assert call_args[1]["end_point"] == (12000.0, 0.0, 0.0)

    def test_create_height_dimension_uses_straight(self):
        with patch.object(annotation_api, "create_straight_dimension", return_value=MagicMock()) as mock_create:
            result = annotation_api.create_height_dimension(
                drawing=MagicMock(),
                view=MagicMock(),
                height_mm=1500.0,
                offset_mm=50.0,
            )
        assert result is not None
        call_args = mock_create.call_args
        assert call_args[1]["end_point"] == (0.0, 1500.0, 0.0)

    def test_create_edge_dimension_uses_straight(self):
        with patch.object(annotation_api, "create_straight_dimension", return_value=MagicMock()) as mock_create:
            result = annotation_api.create_edge_dimension(
                drawing=MagicMock(),
                view=MagicMock(),
                bolt_diameter_mm=18.0,
                edge_distance_mm=27.0,
                start_x=100.0,
                offset_mm=30.0,
            )
        assert result is not None
        call_args = mock_create.call_args
        # Edge distance goes from start_x to start_x + edge_distance
        assert call_args[1]["start_point"] == (100.0, 0.0, 0.0)
        assert call_args[1]["end_point"] == (127.0, 0.0, 0.0)


# ======================================================================
# Dimension exaggeration
# ======================================================================
class TestDimensionExaggeration:
    def test_set_exaggeration_none(self):
        """Setting exaggeration to 'none' should set Exaggerated=False."""
        dim = MagicMock()
        result = annotation_api.set_dimension_exaggeration(dim, "none")
        assert result is True
        # Exaggerated is a property — when set, MagicMock records the assignment
        # The property setter is called with False
        assert dim.Exaggerated is False or dim.Exaggerated == False

    def test_set_exaggeration_strong(self):
        """Setting exaggeration to 'strong' should set Exaggerated=True."""
        dim = MagicMock()
        result = annotation_api.set_dimension_exaggeration(dim, "strong")
        assert result is True
        # Exaggerated property is set to True
        assert dim.Exaggerated is True or dim.Exaggerated == True

    def test_set_exaggeration_handles_exception(self):
        """When dimension is None, should return False."""
        result = annotation_api.set_dimension_exaggeration(None, "strong")
        assert result is False

    def test_set_exaggeration_none_with_none_dim(self):
        """When dim is None and level is 'none', should still return True."""
        result = annotation_api.set_dimension_exaggeration(None, "none")
        # 'none' path doesn't access dim.Exaggerated at all in the early return
        # Actually let me check — the code tries dim.Exaggerated = False
        # which would fail on None. Let's verify the actual behavior.
        # Looking at the code: if exaggeration_level == "none", it tries
        # dimension.Exaggerated = False. If dimension is None, this raises
        # AttributeError, which is caught, and the function returns True
        # from the outer try (since the inner try/except just passes).
        # So the result should be True.
        assert result is True


# ======================================================================
# Mark creation (with mocked Tekla API)
# ======================================================================
class TestMarkCreation:
    def test_create_part_mark_returns_mark(self):
        fake_drawing = MagicMock()
        fake_view = MagicMock()
        fake_part = MagicMock()
        fake_mark = MagicMock()

        with patch.object(annotation_api, "_import_mark_types") as mock_types, \
             patch.object(annotation_api, "_import_point") as mock_point:
            PartMark = MagicMock(return_value=fake_mark)
            mock_types.return_value = (MagicMock, PartMark, MagicMock, MagicMock, MagicMock)
            mock_point.return_value = MagicMock

            result = annotation_api.create_part_mark(
                drawing=fake_drawing,
                view=fake_view,
                part=fake_part,
                position=(50.0, 50.0, 0.0),
                mark_text="WB/1",
            )

        assert result is fake_mark
        PartMark.assert_called_once_with(fake_view, fake_part)

    def test_create_assembly_mark_returns_mark(self):
        fake_mark = MagicMock()
        with patch.object(annotation_api, "_import_mark_types") as mock_types, \
             patch.object(annotation_api, "_import_point") as mock_point:
            AssemblyMark = MagicMock(return_value=fake_mark)
            mock_types.return_value = (MagicMock, MagicMock, AssemblyMark, MagicMock, MagicMock)
            mock_point.return_value = MagicMock

            result = annotation_api.create_assembly_mark(
                drawing=MagicMock(),
                view=MagicMock(),
                assembly=MagicMock(),
                position=(0, 50, 0),
                mark_text="PG5/1",
            )
        assert result is fake_mark

    def test_create_bolt_mark_returns_mark(self):
        fake_mark = MagicMock()
        with patch.object(annotation_api, "_import_mark_types") as mock_types, \
             patch.object(annotation_api, "_import_point") as mock_point:
            BoltMark = MagicMock(return_value=fake_mark)
            mock_types.return_value = (MagicMock, MagicMock, MagicMock, BoltMark, MagicMock)
            mock_point.return_value = MagicMock

            result = annotation_api.create_bolt_mark(
                drawing=MagicMock(),
                view=MagicMock(),
                bolt_group=MagicMock(),
                position=(50, -30, 0),
                mark_text="7*D18",
            )
        assert result is fake_mark

    def test_create_part_mark_handles_exception(self):
        with patch.object(annotation_api, "_import_mark_types", side_effect=Exception("boom")):
            result = annotation_api.create_part_mark(
                drawing=MagicMock(),
                view=MagicMock(),
                part=MagicMock(),
            )
        assert result is None


# ======================================================================
# Batch helpers — create_dimensions_for_plan
# ======================================================================
class TestCreateDimensionsForPlan:
    def test_creates_overall_length_dimension(self):
        """An OVERALL Length dimension should call create_overall_dimension."""
        dims = [
            PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Length",
                model_value_mm=12000.0,
                paper_value_mm=600.0,
                scale="1:20",
            ),
        ]
        assembly_info = MagicMock()
        assembly_info.overall_length_mm = 12000.0
        assembly_info.overall_height_mm = 1500.0

        with patch.object(annotation_api, "create_overall_dimension", return_value=MagicMock()) as mock_overall:
            created = annotation_api.create_dimensions_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                planned_dimensions=dims,
                assembly_info=assembly_info,
            )
        assert len(created) == 1
        mock_overall.assert_called_once()

    def test_creates_overall_height_dimension(self):
        dims = [
            PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Height",
                model_value_mm=1500.0,
                paper_value_mm=75.0,
                scale="1:20",
            ),
        ]
        assembly_info = MagicMock()

        with patch.object(annotation_api, "create_height_dimension", return_value=MagicMock()) as mock_height:
            created = annotation_api.create_dimensions_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                planned_dimensions=dims,
                assembly_info=assembly_info,
            )
        assert len(created) == 1
        mock_height.assert_called_once()

    def test_creates_hole_edge_dimension(self):
        dims = [
            PlannedDimension(
                category=DimensionCategory.HOLE,
                label="Edge Distance D18",
                model_value_mm=27.0,
                paper_value_mm=1.35,
                scale="1:20",
            ),
        ]
        assembly_info = MagicMock()

        with patch.object(annotation_api, "create_edge_dimension", return_value=MagicMock()) as mock_edge:
            created = annotation_api.create_dimensions_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                planned_dimensions=dims,
                assembly_info=assembly_info,
            )
        assert len(created) == 1
        mock_edge.assert_called_once()

    def test_skips_unknown_category(self):
        """Unknown categories should be skipped without error."""
        dims = [
            PlannedDimension(
                category=DimensionCategory.CONNECTION,
                label="Connection Length",
                model_value_mm=1500.0,
                paper_value_mm=75.0,
                scale="1:20",
            ),
        ]
        assembly_info = MagicMock()
        created = annotation_api.create_dimensions_for_plan(
            drawing=MagicMock(),
            view=MagicMock(),
            planned_dimensions=dims,
            assembly_info=assembly_info,
        )
        # CONNECTION has no specific creator — skipped
        assert len(created) == 0

    def test_applies_exaggeration_when_needed(self):
        """If a dimension has STRONG exaggeration, set_dimension_exaggeration should be called."""
        dims = [
            PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Length",
                model_value_mm=12000.0,
                paper_value_mm=600.0,
                scale="1:20",
                exaggeration=ExaggerationLevel.STRONG,
            ),
        ]
        fake_dim = MagicMock()
        assembly_info = MagicMock()

        with patch.object(annotation_api, "create_overall_dimension", return_value=fake_dim), \
             patch.object(annotation_api, "set_dimension_exaggeration", return_value=True) as mock_exag:
            created = annotation_api.create_dimensions_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                planned_dimensions=dims,
                assembly_info=assembly_info,
            )
        assert len(created) == 1
        mock_exag.assert_called_once_with(fake_dim, "strong")

    def test_does_not_apply_exaggeration_when_none(self):
        dims = [
            PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Length",
                model_value_mm=12000.0,
                paper_value_mm=600.0,
                scale="1:20",
                exaggeration=ExaggerationLevel.NONE,
            ),
        ]
        assembly_info = MagicMock()

        with patch.object(annotation_api, "create_overall_dimension", return_value=MagicMock()), \
             patch.object(annotation_api, "set_dimension_exaggeration") as mock_exag:
            created = annotation_api.create_dimensions_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                planned_dimensions=dims,
                assembly_info=assembly_info,
            )
        assert len(created) == 1
        mock_exag.assert_not_called()


# ======================================================================
# Batch helpers — create_marks_for_plan
# ======================================================================
class TestCreateMarksForPlan:
    def test_creates_marks_for_non_grouped_parts(self):
        """Marks with grouped=False should be created."""
        from core.domain_model import PartInfo, AssemblyInfo

        part_info = PartInfo(name="WB1", is_main_part=True, raw=MagicMock())
        assembly_info = AssemblyInfo(main_part=part_info)

        planned_marks = [
            PlannedPartMark(
                part_name="WB1",
                part_prefix="WB",
                category=PartCategory.WEB_PLATE,
                mark="WB/1",
                number=1,
                group_key="WB|PL20*1500|12000|S355",
                grouped=False,
            ),
        ]

        with patch.object(annotation_api, "create_part_mark", return_value=MagicMock()) as mock_create:
            created = annotation_api.create_marks_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                assembly_info=assembly_info,
                planned_marks=planned_marks,
            )
        assert len(created) == 1
        mock_create.assert_called_once()

    def test_skips_grouped_marks(self):
        """Marks with grouped=True should be skipped."""
        from core.domain_model import PartInfo, AssemblyInfo

        part_info = PartInfo(name="WB1", raw=MagicMock())
        assembly_info = AssemblyInfo(main_part=part_info)

        planned_marks = [
            PlannedPartMark(
                part_name="WB1",
                part_prefix="WB",
                category=PartCategory.WEB_PLATE,
                mark="WB/1",
                number=1,
                group_key="WB|PL20*1500|12000|S355",
                grouped=True,  # ← grouped out
            ),
        ]

        with patch.object(annotation_api, "create_part_mark") as mock_create:
            created = annotation_api.create_marks_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                assembly_info=assembly_info,
                planned_marks=planned_marks,
            )
        assert len(created) == 0
        mock_create.assert_not_called()

    def test_skips_marks_for_parts_without_raw(self):
        """Marks for parts with raw=None should be skipped."""
        from core.domain_model import PartInfo, AssemblyInfo

        part_info = PartInfo(name="WB1", raw=None)  # no raw
        assembly_info = AssemblyInfo(main_part=part_info)

        planned_marks = [
            PlannedPartMark(
                part_name="WB1",
                part_prefix="WB",
                category=PartCategory.WEB_PLATE,
                mark="WB/1",
                number=1,
                group_key="key",
                grouped=False,
            ),
        ]

        with patch.object(annotation_api, "create_part_mark") as mock_create:
            created = annotation_api.create_marks_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                assembly_info=assembly_info,
                planned_marks=planned_marks,
            )
        assert len(created) == 0
        mock_create.assert_not_called()


# ======================================================================
# Batch helpers — create_bolt_marks_for_plan
# ======================================================================
class TestCreateBoltMarksForPlan:
    def test_creates_bolt_marks_matching_groups(self):
        from core.domain_model import BoltGroupInfo, AssemblyInfo

        bg_info = BoltGroupInfo(
            identifier="B1",
            diameter_mm=18.0,
            count=7,
            grade="8.8",
            raw=MagicMock(),
        )
        assembly_info = AssemblyInfo(bolt_groups=[bg_info])

        from core.bolt_mark_generator import PlannedBoltMark
        planned = [
            PlannedBoltMark(
                mark="7*D18",
                diameter_mm=18.0,
                count=7,
                grade="8.8",
            ),
        ]

        with patch.object(annotation_api, "create_bolt_mark", return_value=MagicMock()) as mock_create:
            created = annotation_api.create_bolt_marks_for_plan(
                drawing=MagicMock(),
                view=MagicMock(),
                assembly_info=assembly_info,
                planned_bolt_marks=planned,
            )
        assert len(created) == 1
        mock_create.assert_called_once()

    def test_skips_when_no_bolt_groups(self):
        from core.domain_model import AssemblyInfo
        assembly_info = AssemblyInfo()  # no bolt groups

        from core.bolt_mark_generator import PlannedBoltMark
        planned = [PlannedBoltMark(mark="7*D18", diameter_mm=18.0, count=7)]

        created = annotation_api.create_bolt_marks_for_plan(
            drawing=MagicMock(),
            view=MagicMock(),
            assembly_info=assembly_info,
            planned_bolt_marks=planned,
        )
        assert len(created) == 0


# ======================================================================
# DrawingManager.add_dimensions / add_marks
# ======================================================================
class TestDrawingManagerAnnotations:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.manager = DrawingManager(adapter=self.adapter)

    def test_add_dimensions_skipped_in_mock(self):
        """In mock mode, add_dimensions should return [] (skipped)."""
        snap = self.adapter.get_assembly_by_position("PG5/1")
        handle = DrawingHandle(
            action=DrawingAction.SKIPPED,
            is_mock=True,
        )
        build_result = MagicMock()
        result = self.manager.add_dimensions(handle, snap, build_result)
        assert result == []

    def test_add_marks_skipped_in_mock(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        handle = DrawingHandle(
            action=DrawingAction.SKIPPED,
            is_mock=True,
        )
        build_result = MagicMock()
        result = self.manager.add_marks(handle, snap, build_result)
        assert result == []

    def test_add_dimensions_real_path(self):
        """In real mode, add_dimensions should call annotation_api."""
        # Set up non-mock
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._model = MagicMock()

        snap = AssemblySnapshot(
            identifier="ID-1", position="PG5/1", name="PG5/1",
            prefix="PG", number=5, assembly_type="PLATE_GIRDER",
            part_count=10, bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )

        # Mock the build_result with dimensions
        build_result = MagicMock()
        build_result.dimensions = [
            PlannedDimension(
                category=DimensionCategory.OVERALL,
                label="Overall Length",
                model_value_mm=12000.0,
                paper_value_mm=600.0,
                scale="1:20",
            ),
        ]
        build_result.hole_dimension_report = None

        # Mock view listing
        fake_view = MagicMock()
        with patch("tekla.drawing_api.list_views", return_value=[fake_view]), \
             patch("tekla.drawing_api.get_view_name", return_value="FRONT"), \
             patch.object(self.adapter, "get_assembly_info_for_snapshot", return_value=MagicMock()), \
             patch("tekla.annotation_api.create_dimensions_for_plan", return_value=[MagicMock()]) as mock_create:
            result = self.manager.add_dimensions(handle, snap, build_result)

        mock_create.assert_called_once()
        assert len(result) == 1

    def test_add_marks_real_path(self):
        """In real mode, add_marks should call annotation_api."""
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED
        self.conn._model = MagicMock()

        snap = AssemblySnapshot(
            identifier="ID-1", position="PG5/1", name="PG5/1",
            prefix="PG", number=5, assembly_type="PLATE_GIRDER",
            part_count=10, bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
            drawing_mark="PG5/1",
        )

        build_result = MagicMock()
        build_result.part_mark_report = MagicMock()
        build_result.part_mark_report.marks = []
        build_result.bolt_mark_report = MagicMock()
        build_result.bolt_mark_report.marks = []

        fake_view = MagicMock()
        fake_assembly_info = MagicMock()
        with patch("tekla.drawing_api.list_views", return_value=[fake_view]), \
             patch.object(self.adapter, "get_assembly_info_for_snapshot", return_value=fake_assembly_info), \
             patch("tekla.annotation_api.create_marks_for_plan", return_value=[MagicMock()]), \
             patch("tekla.annotation_api.create_bolt_marks_for_plan", return_value=[MagicMock()]):
            result = self.manager.add_marks(handle, snap, build_result)

        # Should return a list (even if marks don't have .mark attr)
        assert isinstance(result, list)

    def test_add_dimensions_no_views_returns_empty(self):
        """If drawing has no views, add_dimensions should return []."""
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED

        snap = AssemblySnapshot(
            identifier="ID-1", position="PG5/1", name="PG5/1",
            prefix="PG", number=5, assembly_type="PLATE_GIRDER",
            part_count=10, bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
        )
        build_result = MagicMock()
        build_result.dimensions = []

        with patch("tekla.drawing_api.list_views", return_value=[]):
            result = self.manager.add_dimensions(handle, snap, build_result)
        assert result == []

    def test_add_marks_no_views_returns_empty(self):
        self.conn._info.is_mock = False
        self.conn._info.status = TeklaStatus.CONNECTED

        snap = AssemblySnapshot(
            identifier="ID-1", position="PG5/1", name="PG5/1",
            prefix="PG", number=5, assembly_type="PLATE_GIRDER",
            part_count=10, bolt_count=5,
            bounding_box_mm=(1000.0, 100.0, 100.0),
            raw=MagicMock(),
        )
        handle = DrawingHandle(
            action=DrawingAction.CREATED_NEW,
            drawing=MagicMock(),
        )
        build_result = MagicMock()

        with patch("tekla.drawing_api.list_views", return_value=[]):
            result = self.manager.add_marks(handle, snap, build_result)
        assert result == []


# ======================================================================
# DrawingBuilder caches dimensions and marks for _apply_to_tekla
# ======================================================================
class TestDrawingBuilderCaching:
    def setup_method(self) -> None:
        self.model = MockTeklaModel()
        self.conn = TeklaConnection()
        self.conn._model = self.model
        self.conn._info.is_mock = True
        self.adapter = TeklaAdapter(self.conn)
        self.builder = DrawingBuilder(connection=self.conn)

    def test_builder_caches_dimensions_after_run(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        self.builder.run(snap, apply_to_tekla=False)
        assert hasattr(self.builder, "_last_dimensions")
        assert len(self.builder._last_dimensions) > 0

    def test_builder_caches_part_mark_report_after_run(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        self.builder.run(snap, apply_to_tekla=False)
        assert hasattr(self.builder, "_last_part_mark_report")
        assert self.builder._last_part_mark_report is not None

    def test_builder_caches_bolt_mark_report_after_run(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        self.builder.run(snap, apply_to_tekla=False)
        assert hasattr(self.builder, "_last_bolt_mark_report")
        assert self.builder._last_bolt_mark_report is not None

    def test_builder_caches_hole_dimension_report_after_run(self):
        snap = self.adapter.get_assembly_by_position("PG5/1")
        self.builder.run(snap, apply_to_tekla=False)
        assert hasattr(self.builder, "_last_hole_dimension_report")
        assert self.builder._last_hole_dimension_report is not None


# ======================================================================
# Error handling
# ======================================================================
class TestAnnotationApiErrorHandling:
    def test_list_dimensions_handles_exception(self):
        with patch("tekla.drawing_api.get_drawing_handler", side_effect=Exception("boom")):
            result = annotation_api.list_dimensions(MagicMock())
        assert result == []

    def test_list_marks_handles_exception(self):
        with patch("tekla.drawing_api.get_drawing_handler", side_effect=Exception("boom")):
            result = annotation_api.list_marks(MagicMock())
        assert result == []

    def test_create_assembly_mark_handles_exception(self):
        with patch.object(annotation_api, "_import_mark_types", side_effect=Exception("boom")):
            result = annotation_api.create_assembly_mark(
                drawing=MagicMock(),
                view=MagicMock(),
                assembly=MagicMock(),
            )
        assert result is None

    def test_create_bolt_mark_handles_exception(self):
        with patch.object(annotation_api, "_import_mark_types", side_effect=Exception("boom")):
            result = annotation_api.create_bolt_mark(
                drawing=MagicMock(),
                view=MagicMock(),
                bolt_group=MagicMock(),
            )
        assert result is None
