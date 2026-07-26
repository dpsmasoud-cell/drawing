"""
Real Tekla Structures 2024 Drawing API Layer.

Low-level helpers that talk directly to the Tekla.Structures.Drawing
namespace to:
    - List existing drawings
    - Find a drawing for a specific assembly
    - Create new assembly drawings
    - Open / close / update drawings
    - Add views to drawings
    - Set drawing properties (paper size, scale, title block, template)

This module is the ONLY place that imports `Tekla.Structures.Drawing.*`
namespaces. Everything else goes through the DrawingManager, which
delegates here.

All calls are wrapped in try/except so a single failing call never
crashes the whole drawing pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.logger import get_logger

log = get_logger("tekla.drawing_api")


# ----------------------------------------------------------------------
# Lazy .NET imports
# ----------------------------------------------------------------------
def _import_drawing_handler():
    """Import the DrawingHandler class — main entry to the Drawing API."""
    from Tekla.Structures.Drawing import DrawingHandler
    return DrawingHandler


def _import_assembly_drawing():
    """Import AssemblyDrawing class."""
    from Tekla.Structures.Drawing import AssemblyDrawing
    return AssemblyDrawing


def _import_drawing_type():
    """Import Drawing.DrawingType enum."""
    from Tekla.Structures.Drawing import Drawing
    return Drawing


def _import_view_base():
    """Import ViewBase class (parent of all view types)."""
    from Tekla.Structures.Drawing import ViewBase
    return ViewBase


def _import_view():
    """Import View class (front/side/top views)."""
    from Tekla.Structures.Drawing import View
    return View


def _import_view_section():
    """Import ViewSection class."""
    try:
        from Tekla.Structures.Drawing import ViewSection
        return ViewSection
    except ImportError:
        return None


def _import_view_detail():
    """Import ViewDetail class."""
    try:
        from Tekla.Structures.Drawing import ViewDetail
        return ViewDetail
    except ImportError:
        return None


def _import_drawing_colors():
    """Import DrawingColors / Color enum for paper color."""
    try:
        from Tekla.Structures.Drawing import Color
        return Color
    except ImportError:
        return None


def _import_paper_size():
    """Import PaperSize class."""
    try:
        from Tekla.Structures.Drawing import PaperSize
        return PaperSize
    except ImportError:
        return None


# ----------------------------------------------------------------------
# DrawingHandler singleton
# ----------------------------------------------------------------------
_drawing_handler_instance: Optional[Any] = None


def get_drawing_handler() -> Any:
    """
    Get a singleton DrawingHandler instance.

    Tekla.Structures.Drawing.DrawingHandler is the main entry point
    to the drawing API. It connects to the running Tekla instance.
    """
    global _drawing_handler_instance
    if _drawing_handler_instance is not None:
        return _drawing_handler_instance

    DrawingHandler = _import_drawing_handler()
    handler = DrawingHandler()
    _drawing_handler_instance = handler
    log.info("DrawingHandler initialized")
    return handler


# ----------------------------------------------------------------------
# Drawing listing & lookup
# ----------------------------------------------------------------------
def list_all_drawings() -> List[Any]:
    """
    Return a list of all drawings in the model.

    Uses DrawingHandler.GetDrawings() which returns a DrawingEnumerator.
    """
    try:
        handler = get_drawing_handler()
        enum = handler.GetDrawings()
        drawings: List[Any] = []
        while enum.MoveNext():
            d = enum.Current
            if d is not None:
                drawings.append(d)
        log.info(f"Listed {len(drawings)} drawings from Tekla")
        return drawings
    except Exception as exc:  # noqa: BLE001
        log.error(f"list_all_drawings failed: {exc}")
        return []


def get_assembly_drawings() -> List[Any]:
    """Return only assembly drawings (filter by type)."""
    try:
        Drawing = _import_drawing_type()
        all_drawings = list_all_drawings()
        AssemblyDrawing = _import_assembly_drawing()
        result: List[Any] = []
        for d in all_drawings:
            if isinstance(d, AssemblyDrawing):
                result.append(d)
        log.info(f"Found {len(result)} assembly drawings")
        return result
    except Exception as exc:  # noqa: BLE001
        log.error(f"get_assembly_drawings failed: {exc}")
        return []


def get_drawing_mark(drawing: Any) -> str:
    """Get the drawing's mark string (e.g. 'PG5/1')."""
    try:
        mark = drawing.Mark
        if mark is not None:
            return str(mark).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def get_drawing_name(drawing: Any) -> str:
    """Get the drawing's name."""
    try:
        name = drawing.Name
        if name is not None:
            return str(name).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def get_drawing_title1(drawing: Any) -> str:
    """Get the drawing's title line 1."""
    try:
        title = drawing.Title1
        if title is not None:
            return str(title).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def find_drawing_for_assembly(assembly_position: str) -> Optional[Any]:
    """
    Find an existing assembly drawing whose Mark matches the given
    assembly position (e.g. 'PG5/1').

    Returns the AssemblyDrawing object, or None if not found.
    """
    try:
        AssemblyDrawing = _import_assembly_drawing()
        drawings = get_assembly_drawings()
        for d in drawings:
            mark = get_drawing_mark(d)
            if mark == assembly_position:
                log.info(f"Found existing drawing for {assembly_position}")
                return d
        # Also try matching by Name as fallback
        for d in drawings:
            name = get_drawing_name(d)
            if name == assembly_position:
                log.info(f"Found existing drawing by name for {assembly_position}")
                return d
        log.info(f"No existing drawing for {assembly_position}")
        return None
    except Exception as exc:  # noqa: BLE001
        log.error(f"find_drawing_for_assembly failed: {exc}")
        return None


# ----------------------------------------------------------------------
# Drawing creation
# ----------------------------------------------------------------------
def create_assembly_drawing(assembly: Any) -> Optional[Any]:
    """
    Create a new assembly drawing for the given Tekla Assembly object.

    Uses DrawingHandler.CreateAssemblyDrawing(assembly).
    Returns the new AssemblyDrawing, or None on failure.
    """
    try:
        handler = get_drawing_handler()
        # Tekla 2024 API: CreateAssemblyDrawing(Assembly, multiDrawing=False)
        # Returns (bool success, AssemblyDrawing drawing)
        result = handler.CreateAssemblyDrawing(assembly)
        if isinstance(result, tuple) and len(result) == 2:
            success, drawing = result
            if success and drawing is not None:
                log.info(f"Created assembly drawing for assembly")
                return drawing
            log.error(f"CreateAssemblyDrawing returned failure")
            return None
        # Some overloads return the drawing directly
        if result is not None:
            log.info("Created assembly drawing")
            return result
        log.error("CreateAssemblyDrawing returned None")
        return None
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_assembly_drawing failed: {exc}")
        return None


def create_assembly_drawing_by_identifier(assembly_identifier: Any) -> Optional[Any]:
    """
    Create an assembly drawing by fetching the assembly via its identifier.

    Used when we only have the identifier string (e.g. from a snapshot)
    rather than the live Assembly object.
    """
    try:
        from Tekla.Structures import Identifier
        from Tekla.Structures.Model import Model

        # If it's a string, convert to Identifier
        if isinstance(assembly_identifier, str):
            try:
                ident = Identifier(int(assembly_identifier))
            except (ValueError, TypeError):
                log.error(f"Invalid identifier string: {assembly_identifier}")
                return None
        else:
            ident = assembly_identifier

        model = Model()
        assembly = model.SelectObject(ident)
        if assembly is None:
            log.error(f"Could not select assembly with identifier {assembly_identifier}")
            return None

        return create_assembly_drawing(assembly)
    except Exception as exc:  # noqa: BLE001
        log.error(f"create_assembly_drawing_by_identifier failed: {exc}")
        return None


# ----------------------------------------------------------------------
# Drawing open / close / activate
# ----------------------------------------------------------------------
def open_drawing(drawing: Any) -> bool:
    """
    Open the given drawing in Tekla's drawing editor.

    Returns True on success.
    """
    try:
        handler = get_drawing_handler()
        # Tekla 2024: DrawingHandler.OpenDrawing(Drawing) or .SetActiveDrawing(Drawing)
        result = handler.OpenDrawing(drawing)
        if isinstance(result, bool):
            log.info("Drawing opened")
            return result
        # Some overloads return the drawing or None
        log.info("Drawing open call returned")
        return result is not None
    except Exception as exc:  # noqa: BLE001
        log.error(f"open_drawing failed: {exc}")
        return False


def close_drawing(drawing: Any, save: bool = True) -> bool:
    """Close the given drawing. If save=True, commit changes first."""
    try:
        if save:
            commit_changes(drawing)
        # DrawingHandler doesn't have an explicit CloseDrawing; closing
        # is done by opening another drawing or by the user.
        log.info("Drawing close requested (commit done)")
        return True
    except Exception as exc:  # noqa: BLE001
        log.error(f"close_drawing failed: {exc}")
        return False


def get_active_drawing() -> Optional[Any]:
    """Return the currently active drawing, or None."""
    try:
        handler = get_drawing_handler()
        return handler.GetActiveDrawing()
    except Exception as exc:  # noqa: BLE001
        log.debug(f"get_active_drawing failed: {exc}")
        return None


def commit_changes(drawing: Optional[Any] = None) -> bool:
    """
    Commit pending changes to the drawing database.

    If `drawing` is provided, calls drawing.CommitChanges().
    Otherwise calls DrawingHandler.CommitChanges().
    """
    try:
        if drawing is not None:
            drawing.CommitChanges()
            log.info("Drawing changes committed (per-drawing)")
            return True
        handler = get_drawing_handler()
        handler.CommitChanges()
        log.info("Drawing changes committed (handler)")
        return True
    except Exception as exc:  # noqa: BLE001
        log.error(f"commit_changes failed: {exc}")
        return False


# ----------------------------------------------------------------------
# Drawing properties
# ----------------------------------------------------------------------
def set_paper_size(drawing: Any, paper_size: str) -> bool:
    """
    Set the drawing's paper size (e.g. 'A1', 'A2', 'A3', 'A4').

    Uses drawing.SetSheetProperties() or similar.
    """
    try:
        PaperSize = _import_paper_size()
        if PaperSize is None:
            log.warning("PaperSize class not available - skipping")
            return False
        # Tekla 2024: PaperSize has static properties A1, A2, A3, A4
        # but the API may vary — try multiple approaches
        size_attr = paper_size.upper()
        if hasattr(PaperSize, size_attr):
            ps = getattr(PaperSize, size_attr)
        else:
            log.warning(f"Unknown paper size: {paper_size}")
            return False

        # Try SetSheetProperties approach
        try:
            sheet_props = drawing.GetSheetProperties()
            sheet_props.Size = ps
            drawing.SetSheetProperties(sheet_props)
            log.info(f"Paper size set to {paper_size}")
            return True
        except Exception:  # noqa: BLE001
            pass

        # Try direct property setter
        try:
            drawing.Size = ps
            log.info(f"Paper size set to {paper_size} (direct)")
            return True
        except Exception:  # noqa: BLE001
            pass

        log.warning(f"Could not set paper size {paper_size}")
        return False
    except Exception as exc:  # noqa: BLE001
        log.error(f"set_paper_size failed: {exc}")
        return False


def set_scale(drawing: Any, scale_str: str) -> bool:
    """
    Set the drawing's overall scale (e.g. '1:20').

    Tekla uses a Scale class with constructor taking a string.
    """
    try:
        from Tekla.Structures.Drawing import Scale
        scale = Scale(scale_str)
        # Try multiple approaches
        try:
            sheet_props = drawing.GetSheetProperties()
            sheet_props.Scale = scale
            drawing.SetSheetProperties(sheet_props)
            log.info(f"Drawing scale set to {scale_str}")
            return True
        except Exception:  # noqa: BLE001
            pass
        try:
            drawing.Scale = scale
            log.info(f"Drawing scale set to {scale_str} (direct)")
            return True
        except Exception:  # noqa: BLE001
            pass
        log.warning(f"Could not set scale {scale_str}")
        return False
    except Exception as exc:  # noqa: BLE001
        log.error(f"set_scale failed: {exc}")
        return False


def set_title(drawing: Any, title1: str = "", title2: str = "", title3: str = "") -> bool:
    """Set the drawing's title lines."""
    try:
        changed = False
        if title1:
            try:
                drawing.Title1 = title1
                changed = True
            except Exception:  # noqa: BLE001
                pass
        if title2:
            try:
                drawing.Title2 = title2
                changed = True
            except Exception:  # noqa: BLE001
                pass
        if title3:
            try:
                drawing.Title3 = title3
                changed = True
            except Exception:  # noqa: BLE001
                pass
        if changed:
            log.info(f"Title set: '{title1}' / '{title2}' / '{title3}'")
        return changed
    except Exception as exc:  # noqa: BLE001
        log.error(f"set_title failed: {exc}")
        return False


def set_template(drawing: Any, template_path: str) -> bool:
    """
    Apply a template (.tpl) to the drawing.

    Uses drawing.SetTemplateFile(templateFileName).
    """
    try:
        if not template_path:
            return False
        from pathlib import Path
        template_name = Path(template_path).name
        drawing.SetTemplateFile(template_name)
        log.info(f"Template applied: {template_name}")
        return True
    except Exception as exc:  # noqa: BLE001
        log.error(f"set_template failed: {exc}")
        return False


# ----------------------------------------------------------------------
# Views — listing & creation
# ----------------------------------------------------------------------
def list_views(drawing: Any) -> List[Any]:
    """
    List all views on the given drawing.

    Uses drawing.GetViews() which returns a ViewBaseEnumerator.
    """
    try:
        enum = drawing.GetViews()
        views: List[Any] = []
        while enum.MoveNext():
            v = enum.Current
            if v is not None:
                views.append(v)
        log.info(f"Listed {len(views)} views on drawing")
        return views
    except Exception as exc:  # noqa: BLE001
        log.error(f"list_views failed: {exc}")
        return []


def get_view_name(view: Any) -> str:
    """Get a view's name."""
    try:
        name = view.Name
        if name is not None:
            return str(name).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def get_view_type(view: Any) -> str:
    """Get the type name of a view (View, ViewSection, ViewDetail)."""
    try:
        return type(view).__name__
    except Exception:  # noqa: BLE001
        return "Unknown"


def add_front_view(drawing: Any, assembly: Any, scale_str: str = "1:20") -> Optional[Any]:
    """
    Add a FRONT view of the assembly to the drawing.

    Uses View constructor with View.ViewAttributes for direction.
    Tekla 2024: View(drawing, assembly, attributes, point, scale)
    """
    try:
        from Tekla.Structures.Drawing import View, ViewAttributes, Coordinate
        from Tekla.Structures.Geometry3d import Point

        attrs = ViewAttributes()
        # Front view: looking along Y axis
        attrs.LoadAttributes("standard")
        scale = _parse_scale(scale_str)

        # Position on paper (top-left)
        position = Point(100.0, 200.0, 0.0)

        view = View(drawing, assembly, attrs, position, scale)
        # Tekla 2024: views are auto-added when constructed with a drawing
        # Some versions require explicit Add
        try:
            drawing.Add(view)
        except Exception:  # noqa: BLE001
            pass  # Already added by constructor
        log.info(f"Front view added (scale {scale_str})")
        return view
    except Exception as exc:  # noqa: BLE001
        log.error(f"add_front_view failed: {exc}")
        return None


def add_top_view(drawing: Any, assembly: Any, scale_str: str = "1:20",
                 position_mm: Tuple[float, float] = (100.0, 100.0)) -> Optional[Any]:
    """Add a TOP view of the assembly."""
    try:
        from Tekla.Structures.Drawing import View, ViewAttributes
        from Tekla.Structures.Geometry3d import Point

        attrs = ViewAttributes()
        attrs.LoadAttributes("standard")
        # Top view: rotate the view direction
        # In Tekla, this is typically done via view attributes or by
        # setting the rotation matrix. For now, use LoadAttributes("top").
        try:
            attrs.LoadAttributes("top")
        except Exception:  # noqa: BLE001
            pass

        scale = _parse_scale(scale_str)
        position = Point(position_mm[0], position_mm[1], 0.0)

        view = View(drawing, assembly, attrs, position, scale)
        try:
            drawing.Add(view)
        except Exception:  # noqa: BLE001
            pass
        log.info(f"Top view added at {position_mm}")
        return view
    except Exception as exc:  # noqa: BLE001
        log.error(f"add_top_view failed: {exc}")
        return None


def add_side_view(drawing: Any, assembly: Any, scale_str: str = "1:20",
                  position_mm: Tuple[float, float] = (300.0, 200.0)) -> Optional[Any]:
    """Add a SIDE (END) view of the assembly."""
    try:
        from Tekla.Structures.Drawing import View, ViewAttributes
        from Tekla.Structures.Geometry3d import Point

        attrs = ViewAttributes()
        attrs.LoadAttributes("standard")
        try:
            attrs.LoadAttributes("end")
        except Exception:  # noqa: BLE001
            pass

        scale = _parse_scale(scale_str)
        position = Point(position_mm[0], position_mm[1], 0.0)

        view = View(drawing, assembly, attrs, position, scale)
        try:
            drawing.Add(view)
        except Exception:  # noqa: BLE001
            pass
        log.info(f"Side view added at {position_mm}")
        return view
    except Exception as exc:  # noqa: BLE001
        log.error(f"add_side_view failed: {exc}")
        return None


def add_section_view(drawing: Any, assembly: Any,
                     cut_position_mm: float = 0.5,
                     label: str = "A-A",
                     scale_str: str = "1:20",
                     position_mm: Tuple[float, float] = (100.0, 50.0)) -> Optional[Any]:
    """
    Add a SECTION view at the given cut position (0.0-1.0 of assembly length).
    """
    try:
        ViewSection = _import_view_section()
        if ViewSection is None:
            log.warning("ViewSection not available in this Tekla version")
            return None

        from Tekla.Structures.Drawing import ViewAttributes
        from Tekla.Structures.Geometry3d import Point, Line, Vector

        attrs = ViewAttributes()
        attrs.LoadAttributes("standard")

        scale = _parse_scale(scale_str)

        # Section cut: line from (cut_x, -100) to (cut_x, 100)
        # This is a heuristic — real Tekla sections need a cut plane defined
        # via the parent view.
        cut_x = cut_position_mm * 1000.0  # placeholder in mm
        cut_line = Line(Point(cut_x, -100.0, 0.0), Point(cut_x, 100.0, 0.0))

        # Section view requires a parent view; without one we can't add a section
        # This is a placeholder — actual section creation needs more setup
        log.warning(
            "Section view creation requires a parent view — this is a "
            "placeholder implementation. Real section views need the parent "
            "view to be created first."
        )
        return None
    except Exception as exc:  # noqa: BLE001
        log.error(f"add_section_view failed: {exc}")
        return None


def add_detail_view(drawing: Any, parent_view: Any,
                    label: str = "Detail A",
                    scale_str: str = "1:10",
                    position_mm: Tuple[float, float] = (400.0, 100.0)) -> Optional[Any]:
    """
    Add a DETAIL view magnifying a region of the parent view.
    """
    try:
        ViewDetail = _import_view_detail()
        if ViewDetail is None:
            log.warning("ViewDetail not available in this Tekla version")
            return None

        from Tekla.Structures.Drawing import ViewAttributes
        from Tekla.Structures.Geometry3d import Point, Circle, Polygon

        attrs = ViewAttributes()
        attrs.LoadAttributes("standard")

        scale = _parse_scale(scale_str)

        # Detail view requires a parent view + a polygon/circle boundary
        log.warning(
            "Detail view creation requires a parent view + boundary — this is "
            "a placeholder implementation. Real detail views need a parent "
            "view and a circular/polygonal boundary."
        )
        return None
    except Exception as exc:  # noqa: BLE001
        log.error(f"add_detail_view failed: {exc}")
        return None


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _parse_scale(scale_str: str) -> Any:
    """Parse '1:20' into a Tekla Scale object, or return 20.0 as fallback."""
    try:
        from Tekla.Structures.Drawing import Scale
        return Scale(scale_str)
    except Exception:  # noqa: BLE001
        # Fallback: return a plain float
        try:
            denom = float(scale_str.split(":")[1])
            return denom
        except (ValueError, IndexError):
            return 20.0


# ----------------------------------------------------------------------
# Diagnostic
# ----------------------------------------------------------------------
def run_drawing_diagnostics() -> Dict[str, Any]:
    """
    Run a diagnostic scan of the drawing database.

    Returns counts of drawings per type.
    """
    result: Dict[str, Any] = {
        "total_drawings": 0,
        "assembly_drawings": 0,
        "single_part_drawings": 0,
        "general_arrangement_drawings": 0,
        "multi_drawings": 0,
        "other_drawings": 0,
        "active_drawing": "",
        "error": "",
    }

    try:
        all_drawings = list_all_drawings()
        result["total_drawings"] = len(all_drawings)

        AssemblyDrawing = _import_assembly_drawing()
        Drawing = _import_drawing_type()

        for d in all_drawings:
            try:
                if isinstance(d, AssemblyDrawing):
                    result["assembly_drawings"] += 1
                elif hasattr(Drawing, "DrawingType"):
                    dtype = d.GetType()
                    if "SinglePart" in str(dtype):
                        result["single_part_drawings"] += 1
                    elif "GADrawing" in str(dtype):
                        result["general_arrangement_drawings"] += 1
                    elif "Multi" in str(dtype):
                        result["multi_drawings"] += 1
                    else:
                        result["other_drawings"] += 1
                else:
                    result["other_drawings"] += 1
            except Exception:  # noqa: BLE001
                result["other_drawings"] += 1

        active = get_active_drawing()
        if active is not None:
            result["active_drawing"] = get_drawing_mark(active) or get_drawing_name(active)

        log.info(
            f"Drawing diagnostics: total={result['total_drawings']}, "
            f"assembly={result['assembly_drawings']}, "
            f"single_part={result['single_part_drawings']}, "
            f"ga={result['general_arrangement_drawings']}"
        )
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
        log.error(f"run_drawing_diagnostics failed: {exc}")

    return result


__all__ = [
    "get_drawing_handler",
    "list_all_drawings",
    "get_assembly_drawings",
    "get_drawing_mark",
    "get_drawing_name",
    "get_drawing_title1",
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
    "get_view_name",
    "get_view_type",
    "add_front_view",
    "add_top_view",
    "add_side_view",
    "add_section_view",
    "add_detail_view",
    "run_drawing_diagnostics",
]
