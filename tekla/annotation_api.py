"""
Real Tekla Structures 2024 Dimension & Mark API Layer.

Low-level helpers that talk directly to the Tekla.Structures.Drawing
namespace to create dimensions and marks on drawings:

    - Dimension creation (overall, edge, hole, etc.)
    - Dimension exaggeration
    - Part mark creation
    - Assembly mark creation
    - Bolt mark creation
    - Section view creation (with cut plane)
    - Detail view creation (with boundary polygon)

This module is the ONLY place that imports Dimension/Mark classes.
Everything else goes through the DrawingManager / Drawing Builder.

All calls are wrapped in try/except so a single failing call never
crashes the whole drawing pipeline.
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from core.logger import get_logger
from tekla import drawing_api as tekla_drawing_api

log = get_logger("tekla.annotation_api")


# ----------------------------------------------------------------------
# Lazy .NET imports
# ----------------------------------------------------------------------
def _import_dimension_types():
    """Import dimension-related classes."""
    from Tekla.Structures.Drawing import (
        Dimension,
        DimensionSet,
        StraightDimension,
        DimensionType,
    )
    return Dimension, DimensionSet, StraightDimension, DimensionType


def _import_mark_types():
    """Import mark-related classes."""
    from Tekla.Structures.Drawing import (
        Mark,
        PartMark,
        AssemblyMark,
        BoltMark,
        MarkBase,
    )
    return Mark, PartMark, AssemblyMark, BoltMark, MarkBase


def _import_point():
    """Import Tekla.Structures.Geometry3d.Point."""
    from Tekla.Structures.Geometry3d import Point
    return Point


def _import_container():
    """Import Container class for mark content."""
    try:
        from Tekla.Structures.Drawing import Container, ContainerElement, TextElement
        return Container, ContainerElement, TextElement
    except ImportError:
        return None, None, None


def _import_line_types():
    """Import line-related classes for dimension lines."""
    try:
        from Tekla.Structures.Drawing import Line, LineType
        return Line, LineType
    except ImportError:
        return None, None


# ----------------------------------------------------------------------
# Dimension creation
# ----------------------------------------------------------------------
def create_straight_dimension(
    drawing: Any,
    view: Any,
    start_point: Tuple[float, float, float],
    end_point: Tuple[float, float, float],
    dimension_line_point: Tuple[float, float, float],
    dimension_type: str = "DIMENSION_TYPE_LINEAR",
) -> Optional[Any]:
    """
    Create a straight dimension on a view.

    Args:
        drawing: The Tekla Drawing object
        view: The ViewBase where the dimension will be placed
        start_point: (x, y, z) in model coordinates — dimension start
        end_point: (x, y, z) in model coordinates — dimension end
        dimension_line_point: (x, y, z) where the dimension line sits
        dimension_type: one of DIMENSION_TYPE_* enum values

    Returns the created StraightDimension, or None on failure.
    """
    try:
        _, _, StraightDimension, DimensionType = _import_dimension_types()
        Point = _import_point()

        # Convert dimension_type string to enum value
        dt = _resolve_dimension_type(DimensionType, dimension_type)

        sp = Point(start_point[0], start_point[1], start_point[2])
        ep = Point(end_point[0], end_point[1], end_point[2])
        dlp = Point(dimension_line_point[0], dimension_line_point[1], dimension_line_point[2])

        dim = StraightDimension(view, sp, ep, dlp, dt)
        try:
            drawing.Add(dim)
        except Exception:  # noqa: BLE001
            pass  # Some versions auto-add
        log.info(
            f"StraightDimension created: "
            f"start=({sp.X:.0f},{sp.Y:.0f}) end=({ep.X:.0f},{ep.Y:.0f})"
        )
        return dim
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_straight_dimension failed: {exc}")
        return None


def _resolve_dimension_type(DimensionType: Any, type_name: str) -> Any:
    """Resolve a dimension type string to its enum value."""
    try:
        if hasattr(DimensionType, type_name):
            return getattr(DimensionType, type_name)
    except Exception:  # noqa: BLE001
        pass
    # Default to LINEAR
    try:
        return DimensionType.DIMENSION_TYPE_LINEAR
    except Exception:  # noqa: BLE001
        return None


def create_overall_dimension(
    drawing: Any,
    view: Any,
    length_mm: float,
    height_mm: float = 0.0,
    offset_mm: float = 50.0,
) -> Optional[Any]:
    """
    Create an overall length dimension along the bottom of the view.

    The dimension goes from (0, 0) to (length_mm, 0) in model coords,
    with the dimension line placed at y = -offset_mm.
    """
    return create_straight_dimension(
        drawing=drawing,
        view=view,
        start_point=(0.0, 0.0, 0.0),
        end_point=(length_mm, 0.0, 0.0),
        dimension_line_point=(length_mm / 2.0, -offset_mm, 0.0),
        dimension_type="DIMENSION_TYPE_LINEAR",
    )


def create_height_dimension(
    drawing: Any,
    view: Any,
    height_mm: float,
    offset_mm: float = 50.0,
) -> Optional[Any]:
    """
    Create an overall height dimension along the right side of the view.
    """
    return create_straight_dimension(
        drawing=drawing,
        view=view,
        start_point=(0.0, 0.0, 0.0),
        end_point=(0.0, height_mm, 0.0),
        dimension_line_point=(-offset_mm, height_mm / 2.0, 0.0),
        dimension_type="DIMENSION_TYPE_LINEAR",
    )


def create_edge_dimension(
    drawing: Any,
    view: Any,
    bolt_diameter_mm: float,
    edge_distance_mm: float,
    start_x: float = 0.0,
    offset_mm: float = 30.0,
) -> Optional[Any]:
    """
    Create an edge distance dimension for a bolt group.
    """
    return create_straight_dimension(
        drawing=drawing,
        view=view,
        start_point=(start_x, 0.0, 0.0),
        end_point=(start_x + edge_distance_mm, 0.0, 0.0),
        dimension_line_point=(start_x + edge_distance_mm / 2.0, -offset_mm, 0.0),
        dimension_type="DIMENSION_TYPE_LINEAR",
    )


def create_hole_spacing_dimension(
    drawing: Any,
    view: Any,
    first_x_mm: float,
    last_x_mm: float,
    offset_mm: float = 40.0,
) -> Optional[Any]:
    """
    Create a dimension showing bolt spacing (first to last bolt).
    """
    return create_straight_dimension(
        drawing=drawing,
        view=view,
        start_point=(first_x_mm, 0.0, 0.0),
        end_point=(last_x_mm, 0.0, 0.0),
        dimension_line_point=(first_x_mm + last_x_mm / 2.0, -offset_mm, 0.0),
        dimension_type="DIMENSION_TYPE_LINEAR",
    )


# ----------------------------------------------------------------------
# Dimension exaggeration
# ----------------------------------------------------------------------
def set_dimension_exaggeration(
    dimension: Any,
    exaggeration_level: str = "none",
) -> bool:
    """
    Apply dimension exaggeration.

    Tekla 2024: dimension.Exaggerated = True/False
    Some versions have a more detailed exaggeration API.
    """
    try:
        if exaggeration_level == "none":
            try:
                dimension.Exaggerated = False
            except Exception:  # noqa: BLE001
                pass
            return True

        try:
            dimension.Exaggerated = True
            log.info(f"Dimension exaggeration set to {exaggeration_level}")
            return True
        except Exception:  # noqa: BLE001
            log.warning("Could not set exaggeration on this dimension type")
            return False
    except Exception as exc:  # noqa: BLE001
        log.error(f"set_dimension_exaggeration failed: {exc}")
        return False


# ----------------------------------------------------------------------
# Mark creation
# ----------------------------------------------------------------------
def create_part_mark(
    drawing: Any,
    view: Any,
    part: Any,
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    mark_text: str = "",
) -> Optional[Any]:
    """
    Create a part mark on a view for the given part.

    Args:
        drawing: The Tekla Drawing object
        view: The ViewBase where the mark will be placed
        part: The Tekla Model.Part object to mark
        position: (x, y, z) where to place the mark
        mark_text: Optional override text (if empty, Tekla uses the part's mark)

    Returns the created PartMark, or None on failure.
    """
    try:
        _, PartMark, _, _, _ = _import_mark_types()
        Point = _import_point()

        mark = PartMark(view, part)
        # Set mark position
        try:
            pt = Point(position[0], position[1], position[2])
            mark.InsertionPoint = pt
        except Exception:  # noqa: BLE001
            pass

        # Override text if specified
        if mark_text:
            try:
                _set_mark_text(mark, mark_text)
            except Exception:  # noqa: BLE001
                pass

        try:
            drawing.Add(mark)
        except Exception:  # noqa: BLE001
            pass
        log.info(f"PartMark created for part at ({position[0]:.0f}, {position[1]:.0f})")
        return mark
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_part_mark failed: {exc}")
        return None


def create_assembly_mark(
    drawing: Any,
    view: Any,
    assembly: Any,
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    mark_text: str = "",
) -> Optional[Any]:
    """
    Create an assembly mark on a view for the given assembly.
    """
    try:
        _, _, AssemblyMark, _, _ = _import_mark_types()
        Point = _import_point()

        mark = AssemblyMark(view, assembly)
        try:
            pt = Point(position[0], position[1], position[2])
            mark.InsertionPoint = pt
        except Exception:  # noqa: BLE001
            pass

        if mark_text:
            try:
                _set_mark_text(mark, mark_text)
            except Exception:  # noqa: BLE001
                pass

        try:
            drawing.Add(mark)
        except Exception:  # noqa: BLE001
            pass
        log.info(f"AssemblyMark created at ({position[0]:.0f}, {position[1]:.0f})")
        return mark
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_assembly_mark failed: {exc}")
        return None


def create_bolt_mark(
    drawing: Any,
    view: Any,
    bolt_group: Any,
    position: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    mark_text: str = "",
) -> Optional[Any]:
    """
    Create a bolt mark on a view for the given bolt group.
    """
    try:
        _, _, _, BoltMark, _ = _import_mark_types()
        Point = _import_point()

        mark = BoltMark(view, bolt_group)
        try:
            pt = Point(position[0], position[1], position[2])
            mark.InsertionPoint = pt
        except Exception:  # noqa: BLE001
            pass

        if mark_text:
            try:
                _set_mark_text(mark, mark_text)
            except Exception:  # noqa: BLE001
                pass

        try:
            drawing.Add(mark)
        except Exception:  # noqa: BLE001
            pass
        log.info(f"BoltMark created at ({position[0]:.0f}, {position[1]:.0f})")
        return mark
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_bolt_mark failed: {exc}")
        return None


def _set_mark_text(mark: Any, text: str) -> bool:
    """
    Override a mark's text content.

    Tekla marks use a Container → ContainerElement → TextElement hierarchy.
    We clear the existing content and add a single text element.
    """
    Container, ContainerElement, TextElement = _import_container()
    if Container is None:
        return False

    try:
        # Get the mark's content container
        content = mark.Content
        if content is None:
            content = Container()
            mark.Content = content

        # Clear existing elements
        try:
            content.Clear()
        except Exception:  # noqa: BLE001
            pass

        # Add new text element
        text_elem = TextElement(text)
        container_elem = ContainerElement()
        container_elem.Add(text_elem)
        content.Add(container_elem)
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug(f"_set_mark_text failed: {exc}")
        return False


# ----------------------------------------------------------------------
# Batch helpers
# ----------------------------------------------------------------------
def create_dimensions_for_plan(
    drawing: Any,
    view: Any,
    planned_dimensions: List[Any],
    assembly_info: Any,
) -> List[Any]:
    """
    Create real Tekla dimensions for a list of PlannedDimension objects.

    Args:
        drawing: The Tekla Drawing
        view: The ViewBase to add dimensions to
        planned_dimensions: List of PlannedDimension objects from DimensionEngine
        assembly_info: AssemblyInfo with bounding box info

    Returns list of created dimension objects.
    """
    from core.dimension_engine import DimensionCategory, ExaggerationLevel

    created: List[Any] = []
    overall_length = assembly_info.overall_length_mm if assembly_info else 1000.0
    overall_height = assembly_info.overall_height_mm if assembly_info else 100.0

    for dim in planned_dimensions:
        try:
            tekla_dim = None

            if dim.category == DimensionCategory.OVERALL and "Length" in dim.label:
                tekla_dim = create_overall_dimension(
                    drawing, view, dim.model_value_mm, offset_mm=50.0
                )
            elif dim.category == DimensionCategory.OVERALL and "Height" in dim.label:
                tekla_dim = create_height_dimension(
                    drawing, view, dim.model_value_mm, offset_mm=50.0
                )
            elif dim.category == DimensionCategory.OVERALL and "Width" in dim.label:
                tekla_dim = create_height_dimension(
                    drawing, view, dim.model_value_mm, offset_mm=-30.0
                )
            elif dim.category == DimensionCategory.HOLE:
                # Hole dimensions: edge distance
                if "Edge" in dim.label:
                    tekla_dim = create_edge_dimension(
                        drawing, view,
                        bolt_diameter_mm=dim.model_value_mm / 1.5,
                        edge_distance_mm=dim.model_value_mm,
                        offset_mm=30.0,
                    )
                # Other hole dims (diameter, spacing) skip for now
            elif dim.category == DimensionCategory.STIFFENER:
                # Stiffener spacing — skip for now (needs actual stiffener positions)
                pass
            elif dim.category == DimensionCategory.MAIN_STRUCTURAL:
                tekla_dim = create_overall_dimension(
                    drawing, view, dim.model_value_mm, offset_mm=60.0
                )

            if tekla_dim is not None:
                # Apply exaggeration if needed
                if dim.exaggeration != ExaggerationLevel.NONE:
                    set_dimension_exaggeration(tekla_dim, dim.exaggeration.value)
                created.append(tekla_dim)

        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create dimension '{dim.label}': {exc}")

    log.info(f"Created {len(created)} dimensions from {len(planned_dimensions)} planned")
    return created


def create_marks_for_plan(
    drawing: Any,
    view: Any,
    assembly_info: Any,
    planned_marks: List[Any],
) -> List[Any]:
    """
    Create real Tekla part marks for a list of PlannedPartMark objects.

    Args:
        drawing: The Tekla Drawing
        view: The ViewBase to add marks to
        assembly_info: AssemblyInfo with main_part + secondary_parts
        planned_marks: List of PlannedPartMark objects from MarkGenerator

    Returns list of created mark objects.
    """
    created: List[Any] = []
    all_parts = assembly_info.all_parts() if assembly_info else []

    for pm in planned_marks:
        try:
            # Skip grouped-out marks
            if pm.grouped:
                continue

            # Find the matching PartInfo by name
            part_info = next((p for p in all_parts if p.name == pm.part_name), None)
            if part_info is None or part_info.raw is None:
                log.debug(f"Skipping mark for {pm.part_name} — no raw part object")
                continue

            # Position: use a simple layout — main part top, secondaries spread
            if pm.is_main_part if hasattr(pm, "is_main_part") else False:
                position = (0.0, 50.0, 0.0)
            else:
                position = (50.0 * len(created), 50.0, 0.0)

            mark = create_part_mark(
                drawing=drawing,
                view=view,
                part=part_info.raw,
                position=position,
                mark_text=pm.mark,
            )
            if mark is not None:
                created.append(mark)
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create mark for {pm.part_name}: {exc}")

    log.info(f"Created {len(created)} part marks from {len(planned_marks)} planned")
    return created


def create_bolt_marks_for_plan(
    drawing: Any,
    view: Any,
    assembly_info: Any,
    planned_bolt_marks: List[Any],
) -> List[Any]:
    """
    Create real Tekla bolt marks for a list of PlannedBoltMark objects.
    """
    created: List[Any] = []

    if not assembly_info or not assembly_info.bolt_groups:
        return created

    for pbm in planned_bolt_marks:
        try:
            # Find the matching BoltGroupInfo by mark text
            bg_info = next(
                (b for b in assembly_info.bolt_groups if b.mark == pbm.mark),
                None,
            )
            if bg_info is None or bg_info.raw is None:
                log.debug(f"Skipping bolt mark {pbm.mark} — no raw bolt group")
                continue

            position = (50.0 * len(created), -30.0, 0.0)
            mark = create_bolt_mark(
                drawing=drawing,
                view=view,
                bolt_group=bg_info.raw,
                position=position,
                mark_text=pbm.mark,
            )
            if mark is not None:
                created.append(mark)
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create bolt mark {pbm.mark}: {exc}")

    log.info(f"Created {len(created)} bolt marks from {len(planned_bolt_marks)} planned")
    return created


# ----------------------------------------------------------------------
# Listing / diagnostics
# ----------------------------------------------------------------------
def list_dimensions(drawing: Any) -> List[Any]:
    """List all dimensions on a drawing."""
    try:
        from Tekla.Structures.Drawing import Dimension
        handler = drawing.GetDrawingHandler()
        # Dimensions are accessed via the drawing's view contents
        views = drawing.GetViews()
        dims: List[Any] = []
        while views.MoveNext():
            view = views.Current
            try:
                contents = view.GetObjects()
                while contents.MoveNext():
                    obj = contents.Current
                    if isinstance(obj, Dimension):
                        dims.append(obj)
            except Exception:  # noqa: BLE001
                pass
        log.info(f"Listed {len(dims)} dimensions on drawing")
        return dims
    except Exception as exc:  # noqa: BLE001
        log.error(f"list_dimensions failed: {exc}")
        return []


def list_marks(drawing: Any) -> List[Any]:
    """List all marks on a drawing."""
    try:
        from Tekla.Structures.Drawing import MarkBase
        views = drawing.GetViews()
        marks: List[Any] = []
        while views.MoveNext():
            view = views.Current
            try:
                contents = view.GetObjects()
                while contents.MoveNext():
                    obj = contents.Current
                    if isinstance(obj, MarkBase):
                        marks.append(obj)
            except Exception:  # noqa: BLE001
                pass
        log.info(f"Listed {len(marks)} marks on drawing")
        return marks
    except Exception as exc:  # noqa: BLE001
        log.error(f"list_marks failed: {exc}")
        return []


# ----------------------------------------------------------------------
# Section View creation (real)
# ----------------------------------------------------------------------
def create_section_view(
    drawing: Any,
    parent_view: Any,
    assembly: Any,
    cut_x_mm: float,
    label: str = "A-A",
    scale_str: str = "1:20",
    position_mm: Tuple[float, float] = (200.0, 50.0),
    depth_mm: float = 200.0,
) -> Optional[Any]:
    """
    Create a section view by cutting the parent view at cut_x_mm.

    Tekla 2024: ViewSection requires:
        - parent_view (ViewBase)
        - a section mark (line) defining the cut
        - section attributes
        - position on paper
        - scale

    Args:
        drawing: The Tekla Drawing object
        parent_view: The parent view (e.g. FRONT view) to cut
        assembly: The assembly object (for the section's content)
        cut_x_mm: X coordinate (in model space) where the cut line goes
        label: Section label (e.g. "A-A")
        scale_str: Scale string like "1:20"
        position_mm: (x, y) on paper where the section view appears
        depth_mm: How deep the section extends (perpendicular to cut line)

    Returns the created ViewSection, or None on failure.
    """
    try:
        from Tekla.Structures.Drawing import (
            ViewSection, ViewSectionAttributes, SectionMark,
        )
        from Tekla.Structures.Geometry3d import Point, Line, Vector

        # Build the cut line: vertical line at cut_x_mm
        cut_start = Point(cut_x_mm, -depth_mm / 2.0, 0.0)
        cut_end = Point(cut_x_mm, depth_mm / 2.0, 0.0)
        cut_line = Line(cut_start, cut_end)

        # Build section attributes
        attrs = ViewSectionAttributes()
        try:
            attrs.LoadAttributes("standard")
        except Exception:  # noqa: BLE001
            pass

        scale = _parse_scale_value(scale_str)

        # Position on paper
        paper_pos = Point(position_mm[0], position_mm[1], 0.0)

        # Create the section view
        # Tekla 2024: ViewSection(drawing, parentView, attrs, point, scale, cutLine, depth)
        # The exact constructor signature varies by Tekla version.
        # Try multiple approaches:

        section = None

        # Approach 1: ViewSection with full constructor
        try:
            section = ViewSection(
                drawing, parent_view, attrs, paper_pos, scale,
                cut_line, depth_mm,
            )
        except Exception:  # noqa: BLE001
            pass

        # Approach 2: ViewSection with simpler constructor
        if section is None:
            try:
                section = ViewSection(drawing, parent_view, attrs, paper_pos, scale)
            except Exception:  # noqa: BLE001
                pass

        # Approach 3: Create section mark on parent view, then derive section
        if section is None:
            try:
                mark = SectionMark(parent_view, cut_start, cut_end)
                attrs.Mark = mark
                section = ViewSection(drawing, parent_view, attrs, paper_pos, scale)
            except Exception:  # noqa: BLE001
                pass

        if section is None:
            log.error(f"Could not create ViewSection with any constructor variant")
            return None

        # Set the section label
        try:
            section.Name = label
        except Exception:  # noqa: BLE001
            pass

        try:
            drawing.Add(section)
        except Exception:  # noqa: BLE001
            pass  # auto-added

        log.info(
            f"Section view '{label}' created at cut x={cut_x_mm:.0f}mm, "
            f"position=({position_mm[0]:.0f}, {position_mm[1]:.0f})"
        )
        return section
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_section_view failed: {exc}")
        return None


# ----------------------------------------------------------------------
# Detail View creation (real)
# ----------------------------------------------------------------------
def create_detail_view(
    drawing: Any,
    parent_view: Any,
    assembly: Any,
    center_x_mm: float,
    center_y_mm: float,
    radius_mm: float = 100.0,
    label: str = "Detail A",
    scale_str: str = "1:10",
    position_mm: Tuple[float, float] = (400.0, 100.0),
) -> Optional[Any]:
    """
    Create a detail view magnifying a circular region of the parent view.

    Tekla 2024: ViewDetail requires:
        - parent_view (ViewBase)
        - a boundary (Circle or Polygon) on the parent view
        - detail attributes
        - position on paper
        - scale (usually larger than parent view)

    Args:
        drawing: The Tekla Drawing object
        parent_view: The parent view to magnify
        assembly: The assembly object
        center_x_mm: X coordinate (model space) of the detail center
        center_y_mm: Y coordinate (model space) of the detail center
        radius_mm: Radius of the circular boundary
        label: Detail label (e.g. "Detail A")
        scale_str: Scale string (usually more zoomed-in, e.g. "1:10")
        position_mm: (x, y) on paper where the detail view appears

    Returns the created ViewDetail, or None on failure.
    """
    try:
        from Tekla.Structures.Drawing import (
            ViewDetail, ViewDetailAttributes, Circle, Polygon,
        )
        from Tekla.Structures.Geometry3d import Point

        # Build the circular boundary on the parent view
        center = Point(center_x_mm, center_y_mm, 0.0)
        boundary = Circle(center, radius_mm)

        # Build detail attributes
        attrs = ViewDetailAttributes()
        try:
            attrs.LoadAttributes("standard")
        except Exception:  # noqa: BLE001
            pass

        scale = _parse_scale_value(scale_str)

        # Position on paper
        paper_pos = Point(position_mm[0], position_mm[1], 0.0)

        # Create the detail view
        detail = None

        # Approach 1: ViewDetail with full constructor
        try:
            detail = ViewDetail(
                drawing, parent_view, attrs, paper_pos, scale, boundary,
            )
        except Exception:  # noqa: BLE001
            pass

        # Approach 2: ViewDetail with simpler constructor
        if detail is None:
            try:
                detail = ViewDetail(drawing, parent_view, attrs, paper_pos, scale)
            except Exception:  # noqa: BLE001
                pass

        # Approach 3: Set boundary after construction
        if detail is None:
            try:
                detail = ViewDetail(drawing, parent_view, attrs, paper_pos, scale)
                detail.Boundary = boundary
            except Exception:  # noqa: BLE001
                pass

        if detail is None:
            log.error("Could not create ViewDetail with any constructor variant")
            return None

        # Set the detail label
        try:
            detail.Name = label
        except Exception:  # noqa: BLE001
            pass

        try:
            drawing.Add(detail)
        except Exception:  # noqa: BLE001
            pass  # auto-added

        log.info(
            f"Detail view '{label}' created at ({center_x_mm:.0f}, {center_y_mm:.0f}), "
            f"r={radius_mm:.0f}mm, position=({position_mm[0]:.0f}, {position_mm[1]:.0f})"
        )
        return detail
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_detail_view failed: {exc}")
        return None


# ----------------------------------------------------------------------
# Batch helpers for section/detail views
# ----------------------------------------------------------------------
def create_section_views_for_plan(
    drawing: Any,
    parent_view: Any,
    assembly: Any,
    planned_sections: List[Any],
    assembly_info: Any,
    scale_str: str = "1:20",
) -> List[Any]:
    """
    Create real Tekla section views from a list of PlannedSectionView objects.

    Each section is placed at cut_position_mm along the assembly length.
    """
    created: List[Any] = []
    overall_length = assembly_info.overall_length_mm if assembly_info else 1000.0

    # Layout: sections go in a row below the main views
    start_x = 50.0
    spacing_x = 150.0

    for i, section in enumerate(planned_sections):
        try:
            cut_x = section.cut_position_mm
            label = section.label
            position = (start_x + i * spacing_x, 30.0)

            view = create_section_view(
                drawing=drawing,
                parent_view=parent_view,
                assembly=assembly,
                cut_x_mm=cut_x,
                label=label,
                scale_str=scale_str,
                position_mm=position,
            )
            if view is not None:
                created.append(view)
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create section '{section.label}': {exc}")

    log.info(f"Created {len(created)} section views from {len(planned_sections)} planned")
    return created


def create_detail_views_for_plan(
    drawing: Any,
    parent_view: Any,
    assembly: Any,
    planned_details: List[Any],
    assembly_info: Any,
    scale_str: str = "1:10",
) -> List[Any]:
    """
    Create real Tekla detail views from a list of PlannedDetailView objects.

    Each detail is placed at center_position_mm along the assembly length.
    """
    created: List[Any] = []
    overall_length = assembly_info.overall_length_mm if assembly_info else 1000.0

    # Layout: details go in a row at the bottom
    start_x = 50.0
    spacing_x = 120.0

    for i, detail in enumerate(planned_details):
        try:
            center_x = detail.center_position_mm
            center_y = 0.0  # at the assembly's main axis
            label = detail.label
            position = (start_x + i * spacing_x, -50.0)

            view = create_detail_view(
                drawing=drawing,
                parent_view=parent_view,
                assembly=assembly,
                center_x_mm=center_x,
                center_y_mm=center_y,
                radius_mm=80.0,
                label=label,
                scale_str=scale_str,
                position_mm=position,
            )
            if view is not None:
                created.append(view)
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create detail '{detail.label}': {exc}")

    log.info(f"Created {len(created)} detail views from {len(planned_details)} planned")
    return created


# ----------------------------------------------------------------------
# Enhanced bolt/hole annotation helpers
# ----------------------------------------------------------------------
def create_bolt_group_dimensions(
    drawing: Any,
    view: Any,
    bolt_group_info: Any,
    offset_mm: float = 30.0,
) -> List[Any]:
    """
    Create all dimensions for a single bolt group:
        - Edge distance (left edge to first bolt)
        - Bolt spacing (first to last bolt)
        - Edge distance (last bolt to right edge)

    Args:
        drawing: The Tekla Drawing
        view: The ViewBase to add dimensions to
        bolt_group_info: BoltGroupInfo with first_x_mm, last_x_mm, hole_diameter_mm
        offset_mm: Vertical offset below the view for dimension lines

    Returns list of created dimension objects.
    """
    created: List[Any] = []

    try:
        first_x = bolt_group_info.first_x_mm
        last_x = bolt_group_info.last_x_mm
        hole_d = bolt_group_info.hole_diameter_mm or bolt_group_info.diameter_mm

        # Edge distance: from 0 to first_x
        if first_x > 0:
            edge_dim = create_edge_dimension(
                drawing=drawing,
                view=view,
                bolt_diameter_mm=hole_d,
                edge_distance_mm=first_x,
                start_x=0.0,
                offset_mm=offset_mm,
            )
            if edge_dim is not None:
                created.append(edge_dim)

        # Bolt spacing: from first_x to last_x
        if last_x > first_x:
            spacing_dim = create_hole_spacing_dimension(
                drawing=drawing,
                view=view,
                first_x_mm=first_x,
                last_x_mm=last_x,
                offset_mm=offset_mm + 15.0,  # stagger below edge dim
            )
            if spacing_dim is not None:
                created.append(spacing_dim)
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_bolt_group_dimensions failed: {exc}")

    return created


def create_all_bolt_dimensions(
    drawing: Any,
    view: Any,
    assembly_info: Any,
    offset_mm: float = 30.0,
) -> List[Any]:
    """
    Create dimensions for all bolt groups in the assembly.

    Each bolt group gets edge distance + spacing dimensions.
    """
    if not assembly_info or not assembly_info.bolt_groups:
        return []

    created: List[Any] = []
    for i, bg in enumerate(assembly_info.bolt_groups):
        try:
            dims = create_bolt_group_dimensions(
                drawing=drawing,
                view=view,
                bolt_group_info=bg,
                offset_mm=offset_mm + i * 25.0,  # stagger each group
            )
            created.extend(dims)
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to create dims for bolt group {bg.mark}: {exc}")

    log.info(f"Created {len(created)} bolt group dimensions from {len(assembly_info.bolt_groups)} groups")
    return created


# ----------------------------------------------------------------------
# Scale parser helper
# ----------------------------------------------------------------------
def _parse_scale_value(scale_str: str) -> Any:
    """Parse '1:20' into a Tekla Scale object, or return a numeric value."""
    try:
        from Tekla.Structures.Drawing import Scale
        return Scale(scale_str)
    except Exception:  # noqa: BLE001
        try:
            denom = float(scale_str.split(":")[1])
            return denom
        except (ValueError, IndexError):
            return 20.0


# ----------------------------------------------------------------------
# Collision detection (real)
# ----------------------------------------------------------------------
def get_annotation_positions(drawing: Any) -> List[dict]:
    """
    Extract all annotation positions from the drawing for collision detection.

    Returns a list of dicts:
        {"type": "dimension"|"mark", "name": str, "x": float, "y": float,
         "width": float, "height": float, "object": Any}
    """
    annotations: List[dict] = []
    try:
        from Tekla.Structures.Drawing import Dimension, MarkBase

        views = drawing.GetViews()
        while views.MoveNext():
            view = views.Current
            try:
                contents = view.GetObjects()
                while contents.MoveNext():
                    obj = contents.Current
                    if obj is None:
                        continue

                    # Get position
                    x, y = 0.0, 0.0
                    try:
                        pt = obj.InsertionPoint
                        if pt is not None:
                            x = float(pt.X)
                            y = float(pt.Y)
                    except Exception:  # noqa: BLE001
                        pass

                    # Estimate size (annotations are ~22mm × 7mm)
                    w, h = 22.0, 7.0

                    if isinstance(obj, Dimension):
                        annotations.append({
                            "type": "dimension",
                            "name": "dim",
                            "x": x, "y": y, "width": w, "height": h,
                            "object": obj,
                        })
                    elif isinstance(obj, MarkBase):
                        name = ""
                        try:
                            name = str(obj.Name or "")
                        except Exception:  # noqa: BLE001
                            pass
                        annotations.append({
                            "type": "mark",
                            "name": name,
                            "x": x, "y": y, "width": w, "height": h,
                            "object": obj,
                        })
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        log.error(f"get_annotation_positions failed: {exc}")
    return annotations


def detect_collisions(annotations: List[dict]) -> List[dict]:
    """
    Detect overlapping annotation pairs.

    Returns a list of collision dicts:
        {"a": dict, "b": dict, "overlap_area": float}
    """
    collisions: List[dict] = []
    n = len(annotations)
    for i in range(n):
        for j in range(i + 1, n):
            a = annotations[i]
            b = annotations[j]
            # Rectangle overlap test
            ax2 = a["x"] + a["width"]
            ay2 = a["y"] + a["height"]
            bx2 = b["x"] + b["width"]
            by2 = b["y"] + b["height"]

            if not (ax2 <= b["x"] or bx2 <= a["x"] or ay2 <= b["y"] or by2 <= a["y"]):
                overlap_w = min(ax2, bx2) - max(a["x"], b["x"])
                overlap_h = min(ay2, by2) - max(a["y"], b["y"])
                overlap_area = overlap_w * overlap_h
                collisions.append({
                    "a": a,
                    "b": b,
                    "overlap_area": overlap_area,
                })
    return collisions


def reposition_annotation(annotation_obj: Any, new_x: float, new_y: float) -> bool:
    """
    Move an annotation to a new position on the drawing.

    Returns True on success.
    """
    try:
        from Tekla.Structures.Geometry3d import Point
        pt = Point(new_x, new_y, 0.0)
        annotation_obj.InsertionPoint = pt
        return True
    except Exception as exc:  # noqa: BLE001
        log.debug(f"reposition_annotation failed: {exc}")
        return False


def optimize_layout(drawing: Any, max_iterations: int = 3) -> dict:
    """
    Run collision detection + repositioning on the drawing.

    Iterates up to max_iterations times:
        1. Get all annotation positions
        2. Detect collisions
        3. For each collision, try to move the second annotation
        4. Repeat until no collisions or max iterations reached

    Returns a report dict:
        {"iterations": int, "collisions_found": int, "collisions_resolved": int,
         "remaining_collisions": int}
    """
    total_found = 0
    total_resolved = 0

    for iteration in range(max_iterations):
        annotations = get_annotation_positions(drawing)
        collisions = detect_collisions(annotations)
        total_found += len(collisions)

        if not collisions:
            break

        resolved_this_iter = 0
        for collision in collisions:
            # Try moving 'b' 20mm to the right
            b = collision["b"]
            new_x = b["x"] + 20.0
            new_y = b["y"]
            if reposition_annotation(b["object"], new_x, new_y):
                resolved_this_iter += 1
        total_resolved += resolved_this_iter

        # Commit changes after each iteration
        try:
            drawing.CommitChanges()
        except Exception:  # noqa: BLE001
            pass

    # Final collision count
    final_annotations = get_annotation_positions(drawing)
    remaining = len(detect_collisions(final_annotations))

    report = {
        "iterations": min(max_iterations, total_found if total_found > 0 else 1),
        "collisions_found": total_found,
        "collisions_resolved": total_resolved,
        "remaining_collisions": remaining,
    }
    log.info(
        f"Layout optimization: {report['collisions_found']} found, "
        f"{report['collisions_resolved']} resolved, "
        f"{report['remaining_collisions']} remaining"
    )
    return report


# ----------------------------------------------------------------------
# Drawing validation (real)
# ----------------------------------------------------------------------
def validate_drawing(drawing: Any) -> dict:
    """
    Validate the drawing content after creation.

    Checks:
        - Drawing is not empty
        - Has at least one view
        - Has at least one dimension
        - Has at least one mark
        - No annotation collisions remain

    Returns a dict:
        {"valid": bool, "checks": List[dict], "warnings": List[str], "errors": List[str]}
    """
    checks: List[dict] = []
    warnings: List[str] = []
    errors: List[str] = []

    # Check 1: Drawing not empty
    views = tekla_drawing_api.list_views(drawing)
    has_views = len(views) > 0
    checks.append({
        "name": "has_views",
        "passed": has_views,
        "detail": f"{len(views)} view(s) found",
    })
    if not has_views:
        errors.append("Drawing has no views")

    # Check 2: Has dimensions
    dims = list_dimensions(drawing)
    has_dims = len(dims) > 0
    checks.append({
        "name": "has_dimensions",
        "passed": has_dims,
        "detail": f"{len(dims)} dimension(s) found",
    })
    if not has_dims:
        warnings.append("Drawing has no dimensions")

    # Check 3: Has marks
    marks = list_marks(drawing)
    has_marks = len(marks) > 0
    checks.append({
        "name": "has_marks",
        "passed": has_marks,
        "detail": f"{len(marks)} mark(s) found",
    })
    if not has_marks:
        warnings.append("Drawing has no marks")

    # Check 4: No remaining collisions
    annotations = get_annotation_positions(drawing)
    collisions = detect_collisions(annotations)
    no_collisions = len(collisions) == 0
    checks.append({
        "name": "no_collisions",
        "passed": no_collisions,
        "detail": f"{len(collisions)} collision(s) detected",
    })
    if not no_collisions:
        warnings.append(f"{len(collisions)} annotation collision(s) remain")

    # Overall valid
    valid = all(c["passed"] for c in checks if c["name"] in ("has_views",))
    # Only has_views is a hard error; others are warnings

    result = {
        "valid": valid,
        "checks": checks,
        "warnings": warnings,
        "errors": errors,
        "view_count": len(views),
        "dimension_count": len(dims),
        "mark_count": len(marks),
        "collision_count": len(collisions),
    }
    log.info(
        f"Drawing validation: valid={valid}, views={len(views)}, "
        f"dims={len(dims)}, marks={len(marks)}, collisions={len(collisions)}"
    )
    return result


__all__ = [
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
    "create_section_view",
    "create_detail_view",
    "create_section_views_for_plan",
    "create_detail_views_for_plan",
    "create_bolt_group_dimensions",
    "create_all_bolt_dimensions",
    "get_annotation_positions",
    "detect_collisions",
    "reposition_annotation",
    "optimize_layout",
    "validate_drawing",
    "list_dimensions",
    "list_marks",
]
