"""
Real Tekla Structures 2024 Model Query Layer.

Low-level helpers that talk directly to the Tekla Open API to enumerate
assemblies, read the current selection, and extract report fields.

This module is the ONLY place that imports `Tekla.Structures.Model.*`
namespaces for query purposes. Everything else goes through the
TeklaAdapter, which delegates here when running against a live model.

All calls are wrapped in try/except so a single failing object never
crashes the whole enumeration.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.logger import get_logger

log = get_logger("tekla.model_query")


# ----------------------------------------------------------------------
# Lazy .NET imports (only available when running against real Tekla)
# ----------------------------------------------------------------------
def _import_model_object_enum():
    """Import ModelObject.ModelObjectEnum for type filtering.

    In Tekla Structures 2024, ModelObject lives in Tekla.Structures.Model,
    NOT in Tekla.Structures. The previous import `from Tekla.Structures
    import ModelObject` fails with:
        cannot import name 'ModelObject' from 'Tekla.Structures'
    """
    from Tekla.Structures.Model import ModelObject
    return ModelObject


def _import_assembly_type():
    """Import the Assembly class for isinstance checks."""
    from Tekla.Structures.Model import Assembly
    return Assembly


def _import_part_type():
    """Import the Part class for isinstance checks."""
    from Tekla.Structures.Model import Part
    return Part


def _import_bolt_group_type():
    """Import BoltGroup for isinstance checks."""
    from Tekla.Structures.Model import BoltGroup
    return BoltGroup


# ----------------------------------------------------------------------
# Enumeration
# ----------------------------------------------------------------------
def count_all_model_objects(model: Any) -> int:
    """Count every model object (any type). Used for diagnostics."""
    try:
        selector = model.GetModelObjectSelector()
        enum = selector.GetAllObjects()
        count = 0
        while enum.MoveNext():
            count += 1
        return count
    except Exception as exc:  # noqa: BLE001
        log.error(f"count_all_model_objects failed: {exc}")
        return 0


def count_objects_by_type(model: Any, enum_value: Any) -> int:
    """Count model objects of a specific ModelObjectEnum type."""
    try:
        selector = model.GetModelObjectSelector()
        enum = selector.GetAllObjectsWithType(enum_value)
        count = 0
        while enum.MoveNext():
            count += 1
        return count
    except Exception as exc:  # noqa: BLE001
        log.error(f"count_objects_by_type failed: {exc}")
        return 0


def enumerate_assemblies(model: Any) -> List[Any]:
    """
    Return a list of all Assembly objects in the model.

    Tries multiple strategies in order:
        1. ModelObjectSelector.GetAllObjectsWithType(ASSEMBLY)
        2. ModelObjectSelector.GetAllObjects() + isinstance(Assembly) filter

    Logs detailed progress at each step so failures are diagnosable.
    """
    # Strategy 1: GetAllObjectsWithType(ASSEMBLY)
    try:
        ModelObject = _import_model_object_enum()
        log.info("Strategy 1: GetAllObjectsWithType(ASSEMBLY)")
        selector = model.GetModelObjectSelector()
        enum = selector.GetAllObjectsWithType(ModelObject.ModelObjectEnum.ASSEMBLY)
        assemblies: List[Any] = []
        while enum.MoveNext():
            asm = enum.Current
            if asm is not None:
                assemblies.append(asm)
        log.info(f"Strategy 1 succeeded: {len(assemblies)} assemblies found")
        if assemblies:
            return assemblies
        log.warning("Strategy 1 returned 0 assemblies — trying Strategy 2")
    except ImportError as exc:
        log.error(f"Strategy 1 import failed: {exc}")
        log.error(f"  Attempted: from Tekla.Structures.Model import ModelObject")
    except Exception as exc:  # noqa: BLE001
        log.error(f"Strategy 1 failed: {type(exc).__name__}: {exc}")

    # Strategy 2: GetAllObjects() + isinstance filter
    try:
        log.info("Strategy 2: GetAllObjects() + isinstance(Assembly) filter")
        Assembly = _import_assembly_type()
        selector = model.GetModelObjectSelector()
        enum = selector.GetAllObjects()
        assemblies = []
        total_count = 0
        while enum.MoveNext():
            obj = enum.Current
            total_count += 1
            if obj is not None and isinstance(obj, Assembly):
                assemblies.append(obj)
        log.info(
            f"Strategy 2: scanned {total_count} total objects, "
            f"found {len(assemblies)} assemblies"
        )
        if assemblies:
            return assemblies
        log.warning(
            f"Strategy 2 returned 0 assemblies (scanned {total_count} objects). "
            "The model may not have assemblies, or they need to be numbered."
        )
    except ImportError as exc:
        log.error(f"Strategy 2 import failed: {exc}")
    except Exception as exc:  # noqa: BLE001
        log.error(f"Strategy 2 failed: {type(exc).__name__}: {exc}")

    log.error(
        "All enumeration strategies failed. Check that the model contains "
        "assemblies and that Tekla Open API is properly loaded."
    )
    return []


def enumerate_selected_objects(model: Any) -> List[Any]:
    """
    Return a list of the currently selected objects in the Tekla model.

    Uses Tekla.Structures.Model.UI.ModelObjectSelector.GetSelectedObjects().
    """
    try:
        from Tekla.Structures.Model.UI import ModelObjectSelector as UISelector
        ui_selector = UISelector()
        enum = ui_selector.GetSelectedObjects()
        selected: List[Any] = []
        while enum.MoveNext():
            obj = enum.Current
            if obj is not None:
                selected.append(obj)
        log.info(f"Read {len(selected)} selected objects from Tekla")
        return selected
    except Exception as exc:  # noqa: BLE001
        log.error(f"enumerate_selected_objects failed: {exc}")
        return []


# ----------------------------------------------------------------------
# Report field extraction
# ----------------------------------------------------------------------
def get_report_field(obj: Any, field_name: str, default: str = "") -> str:
    """
    Extract a report field value from a Tekla ModelObject.

    Tekla's GetReportField(string, out string) returns (bool, string) in
    pythonnet 3.x. We handle both the tuple form and the direct-string form
    defensively.
    """
    try:
        result = obj.GetReportField(field_name)
        # pythonnet 3.x: returns tuple (success, value)
        if isinstance(result, tuple) and len(result) == 2:
            success, value = result
            if success:
                return str(value).strip() if value else default
            return default
        # Some overloads return the value directly
        if result is None:
            return default
        return str(result).strip()
    except Exception:  # noqa: BLE001
        return default


def get_double_report_field(obj: Any, field_name: str, default: float = 0.0) -> float:
    """Extract a numeric report field. Tekla returns these as strings."""
    raw = get_report_field(obj, field_name, "")
    if not raw:
        return default
    try:
        # Tekla uses decimal separator based on locale; handle both . and ,
        cleaned = raw.replace(",", ".").strip()
        return float(cleaned)
    except (ValueError, TypeError):
        return default


# ----------------------------------------------------------------------
# Assembly-level queries
# ----------------------------------------------------------------------
def get_assembly_identifier(asm: Any) -> str:
    """Get a string identifier for the assembly."""
    try:
        ident = asm.Identifier
        if ident is not None:
            return str(ident.ToString())
    except Exception:  # noqa: BLE001
        pass
    try:
        return str(asm.ID)
    except Exception:  # noqa: BLE001
        return ""


def get_assembly_position(asm: Any) -> str:
    """
    Get the assembly position string (e.g. 'COLUMN/1', 'PG5/1').

    The ASSEMBLY_POS report field is the canonical way to get this.
    Does NOT fall back to asm.Name — Name and Position are separate
    concepts and must not be conflated.
    """
    pos = get_report_field(asm, "ASSEMBLY_POS", "")
    if pos:
        return pos
    # No fallback to Name — return empty so caller can handle
    log.debug("ASSEMBLY_POS report field is empty for this assembly")
    return ""


def get_assembly_name(asm: Any) -> str:
    """
    Get the assembly name. This is the user-defined Name property,
    separate from the position (ASSEMBLY_POS).
    """
    try:
        name = asm.Name
        if name:
            return str(name).strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def get_assembly_weight(asm: Any) -> float:
    """Get assembly weight in kg via report field."""
    return get_double_report_field(asm, "WEIGHT", 0.0)


def get_main_part(asm: Any) -> Optional[Any]:
    """Get the main part of the assembly. Returns None if not available."""
    try:
        part = asm.GetMainPart()
        if part is not None:
            return part
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetMainPart failed: {exc}")
    return None


def get_main_part_info(asm: Any) -> Dict[str, Any]:
    """
    Extract main part info: name, profile, material, length, weight.
    Returns a dict with empty defaults if main part is unavailable.
    """
    info: Dict[str, Any] = {
        "name": "",
        "profile": "",
        "material": "",
        "length_mm": 0.0,
        "weight_kg": 0.0,
        "class": "",
    }
    main = get_main_part(asm)
    if main is None:
        return info

    try:
        info["name"] = str(main.Name or "")
    except Exception:  # noqa: BLE001
        pass

    info["profile"] = get_report_field(main, "PROFILE", "")
    info["material"] = get_report_field(main, "MATERIAL", "")
    info["length_mm"] = get_double_report_field(main, "LENGTH", 0.0)
    info["weight_kg"] = get_double_report_field(main, "WEIGHT", 0.0)
    info["class"] = get_report_field(main, "CLASS", "")
    return info


def count_parts(asm: Any) -> int:
    """
    Count parts in the assembly: 1 (main) + secondaries.
    Returns at least 1 if the assembly has a main part.
    """
    count = 0
    main = get_main_part(asm)
    if main is not None:
        count = 1
    try:
        secondaries = asm.GetSecondaries()
        if secondaries is not None:
            while secondaries.MoveNext():
                count += 1
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetSecondaries failed: {exc}")
    return count


def count_bolts(asm: Any) -> int:
    """
    Count bolt groups (not individual bolts) in the assembly.
    Returns the number of BoltGroup objects.
    """
    count = 0
    try:
        bolts = asm.GetBolts()
        if bolts is not None:
            while bolts.MoveNext():
                count += 1
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetBolts failed: {exc}")
    return count


def count_welds(asm: Any) -> int:
    """Count welds in the assembly."""
    count = 0
    try:
        welds = asm.GetWelds()
        if welds is not None:
            while welds.MoveNext():
                count += 1
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetWelds failed: {exc}")
    return count


# ----------------------------------------------------------------------
# Detailed part / bolt / weld extraction
# ----------------------------------------------------------------------
def extract_part_info(part: Any, is_main_part: bool = False) -> "PartInfo":
    """
    Build a PartInfo dataclass from a Tekla Part object.

    Extracts: identifier, name, position, profile, material, class,
    length, width, thickness, height, weight.
    """
    from core.domain_model import PartInfo

    info = PartInfo(
        is_main_part=is_main_part,
        raw=part,
    )

    # Identifier
    try:
        ident = part.Identifier
        if ident is not None:
            info.identifier = str(ident.ToString())
    except Exception:  # noqa: BLE001
        pass

    # Name
    try:
        info.name = str(part.Name or "")
    except Exception:  # noqa: BLE001
        pass

    # Position (PART_POS report field)
    info.position = get_report_field(part, "PART_POS", "") or info.name

    # Profile, material, class
    info.profile = get_report_field(part, "PROFILE", "")
    info.material = get_report_field(part, "MATERIAL", "")
    info.class_name = get_report_field(part, "CLASS", "")

    # Length, weight
    info.length_mm = get_double_report_field(part, "LENGTH", 0.0)
    info.weight_kg = get_double_report_field(part, "WEIGHT", 0.0)

    # For plates, extract width/thickness from profile string
    # Tekla plate profiles look like "PL20*400" (thickness*width)
    if info.profile.upper().startswith("PL"):
        w, t = _parse_plate_profile(info.profile)
        info.thickness_mm = t
        info.width_mm = w
    else:
        # Try report fields for sections
        info.height_mm = get_double_report_field(part, "HEIGHT", 0.0)
        info.width_mm = get_double_report_field(part, "WIDTH", 0.0)
        info.thickness_mm = get_double_report_field(part, "FLANGE_THICKNESS", 0.0)

    # Parse prefix/number from position
    info.prefix, info.number = _split_prefix_number(info.position)

    return info


def _parse_plate_profile(profile: str) -> tuple[float, float]:
    """
    Parse 'PL20*400' → (width=400, thickness=20).
    Returns (0, 0) if parse fails.
    """
    if not profile:
        return (0.0, 0.0)
    # Strip leading "PL" prefix
    rest = profile.upper()
    if rest.startswith("PL"):
        rest = rest[2:]
    # Split on '*' or 'X'
    parts = rest.replace("X", "*").split("*")
    if len(parts) >= 2:
        try:
            t = float(parts[0])
            w = float(parts[1])
            return (w, t)
        except (ValueError, TypeError):
            pass
    return (0.0, 0.0)


def _split_prefix_number(position: str) -> tuple[str, int]:
    """'PG5/1' → ('PG', 5). 'WB/202' → ('WB', 202)."""
    if not position:
        return "", 0
    head = position.split("/")[0].strip()
    idx = 0
    while idx < len(head) and not head[idx].isdigit():
        idx += 1
    prefix = head[:idx]
    rest = head[idx:]
    try:
        number = int(rest) if rest else 0
    except ValueError:
        digits = "".join(ch for ch in rest if ch.isdigit())
        number = int(digits) if digits else 0
    return prefix, number


def extract_bolt_group_info(bolt_group: Any) -> "BoltGroupInfo":
    """
    Build a BoltGroupInfo from a Tekla BoltGroup object.

    Extracts: identifier, diameter, standard, grade, type, count,
    hole type, hole diameter, spacing.
    """
    from core.domain_model import BoltGroupInfo

    info = BoltGroupInfo(raw=bolt_group)

    # Identifier
    try:
        ident = bolt_group.Identifier
        if ident is not None:
            info.identifier = str(ident.ToString())
    except Exception:  # noqa: BLE001
        pass

    # Bolt diameter
    try:
        info.diameter_mm = float(bolt_group.BoltSize)
    except Exception:  # noqa: BLE001
        info.diameter_mm = get_double_report_field(bolt_group, "BOLT_SIZE", 0.0)

    # Standard, grade, type
    info.standard = get_report_field(bolt_group, "BOLT_STANDARD", "")
    info.grade = get_report_field(bolt_group, "BOLT_GRADE", "")
    info.bolt_type = get_report_field(bolt_group, "BOLT_TYPE", "")
    if not info.bolt_type:
        try:
            info.bolt_type = str(getattr(bolt_group, "BoltType", "") or "")
        except Exception:  # noqa: BLE001
            pass

    # Count: BoltArray has BoltPositions.Count; BoltGroup has BoltPositions too
    try:
        positions = bolt_group.GetBoltPositions()
        if positions is not None:
            info.count = int(positions.Count)
    except Exception:  # noqa: BLE001
        # Fallback: try Count property directly
        try:
            info.count = int(getattr(bolt_group, "BoltPositions", []).Count)
        except Exception:  # noqa: BLE001
            info.count = 1

    # Hole type and diameter
    try:
        info.hole_type = str(getattr(bolt_group, "HoleType", "") or "")
    except Exception:  # noqa: BLE001
        pass
    try:
        info.hole_diameter_mm = float(getattr(bolt_group, "HoleDiameter", 0.0) or 0.0)
    except Exception:  # noqa: BLE001
        # Fallback: diameter + standard clearance
        info.hole_diameter_mm = info.diameter_mm + 2.0  # rough estimate

    # Spacing
    try:
        positions = bolt_group.GetBoltPositions()
        if positions is not None and positions.Count > 0:
            info.first_x_mm = float(positions[0].X)
            info.last_x_mm = float(positions[int(positions.Count) - 1].X)
    except Exception:  # noqa: BLE001
        pass

    return info


def extract_weld_info(weld: Any) -> "WeldInfo":
    """
    Build a WeldInfo from a Tekla Weld object.
    """
    from core.domain_model import WeldInfo

    info = WeldInfo(raw=weld)

    try:
        ident = weld.Identifier
        if ident is not None:
            info.identifier = str(ident.ToString())
    except Exception:  # noqa: BLE001
        pass

    try:
        info.weld_type = str(getattr(weld, "Type", "") or getattr(weld, "WeldType", "") or "")
    except Exception:  # noqa: BLE001
        pass

    info.size_mm = get_double_report_field(weld, "SIZE", 0.0)
    info.length_mm = get_double_report_field(weld, "LENGTH", 0.0)
    info.throat_mm = get_double_report_field(weld, "THROAT", 0.0)
    info.standard = get_report_field(weld, "STANDARD", "")

    return info


def build_assembly_info(asm: Any, is_mock: bool = False) -> "AssemblyInfo":
    """
    Build a complete AssemblyInfo dataclass from a real Tekla Assembly.

    Extracts: main part, all secondaries, all bolt groups, all welds.
    This is the primary entry point used by TeklaAdapter.
    """
    from core.domain_model import AssemblyInfo

    info = AssemblyInfo(
        identifier=get_assembly_identifier(asm),
        position=get_assembly_position(asm),
        name=get_assembly_name(asm),
        raw=asm,
        is_mock=is_mock,
    )
    info.bounding_box_mm = get_bounding_box_mm(asm)
    info.weight_kg = get_assembly_weight(asm)

    # Parse prefix/number from position
    info.prefix, info.number = _split_prefix_number(info.position)

    # Main part
    main = get_main_part(asm)
    if main is not None:
        info.main_part = extract_part_info(main, is_main_part=True)

    # Secondary parts
    try:
        secondaries = asm.GetSecondaries()
        if secondaries is not None:
            while secondaries.MoveNext():
                part = secondaries.Current
                if part is not None:
                    info.secondary_parts.append(
                        extract_part_info(part, is_main_part=False)
                    )
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetSecondaries failed: {exc}")

    # Bolt groups
    try:
        bolts = asm.GetBolts()
        if bolts is not None:
            while bolts.MoveNext():
                bg = bolts.Current
                if bg is not None:
                    info.bolt_groups.append(extract_bolt_group_info(bg))
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetBolts failed: {exc}")

    # Welds
    try:
        welds = asm.GetWelds()
        if welds is not None:
            while welds.MoveNext():
                w = welds.Current
                if w is not None:
                    info.welds.append(extract_weld_info(w))
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetWelds failed: {exc}")

    return info


def get_bounding_box_mm(asm: Any) -> Tuple[float, float, float]:
    """
    Get the assembly bounding box as (length_mm, width_mm, height_mm).

    Uses GetBoundingBox() if available; falls back to (0, 0, 0).
    """
    try:
        aabb = asm.GetBoundingBox()
        if aabb is None:
            return (0.0, 0.0, 0.0)
        minp = aabb.MinPoint
        maxp = aabb.MaxPoint
        if minp is None or maxp is None:
            return (0.0, 0.0, 0.0)
        length = abs(float(maxp.X) - float(minp.X))
        width = abs(float(maxp.Y) - float(minp.Y))
        height = abs(float(maxp.Z) - float(minp.Z))
        return (length, width, height)
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetBoundingBox failed: {exc}")
        return (0.0, 0.0, 0.0)


# ----------------------------------------------------------------------
# Selection → Assembly resolution
# ----------------------------------------------------------------------
def resolve_selection_to_assemblies(selected_objects: List[Any]) -> List[Any]:
    """
    Convert a list of selected Tekla objects into a de-duplicated list of
    Assembly objects.

    Handles:
      - Directly selected Assembly objects
      - Selected Part objects (main or secondary) → find parent assembly
      - Multiple parts from the same assembly → return one assembly
      - Multiple assemblies → return all
      - Rebars, bolts, welds → walk to their host part then to assembly
    """
    Assembly = _import_assembly_type()
    Part = _import_part_type()

    seen_ids: set[str] = set()
    assemblies: List[Any] = []
    skipped_count = 0

    for obj in selected_objects:
        asm = None
        try:
            if isinstance(obj, Assembly):
                asm = obj
            elif isinstance(obj, Part):
                asm = _find_parent_assembly(obj)
            else:
                # Bolts, welds, rebar, etc. — try walking up to a part first
                asm = _find_parent_assembly_from_other(obj)
        except Exception as exc:  # noqa: BLE001
            log.debug(f"Failed to resolve object to assembly: {exc}")
            skipped_count += 1
            continue

        if asm is None:
            skipped_count += 1
            continue

        # De-duplicate by identifier
        ident = get_assembly_identifier(asm)
        if ident in seen_ids:
            continue
        seen_ids.add(ident)
        assemblies.append(asm)

    if skipped_count > 0:
        log.info(
            f"resolve_selection_to_assemblies: {len(assemblies)} unique "
            f"assemblies, {skipped_count} object(s) skipped"
        )
    return assemblies


def _find_parent_assembly(part: Any) -> Optional[Any]:
    """
    Find the parent Assembly of a Part.

    Tries multiple strategies in order:
      1. part.GetAssembly()                 — most direct API
      2. GetIntegerReportField("ID")        — fallback by report field
      3. GetReportField("ASSEMBLY.ID")      — fallback by report field
      4. Walk via model.GetModelObjectSelector().GetObjectsByFilter
         (not implemented — too expensive)
    """
    # Strategy 1: direct API
    try:
        asm = part.GetAssembly()
        if asm is not None:
            Assembly = _import_assembly_type()
            if isinstance(asm, Assembly):
                return asm
            # Some Tekla versions return a non-Assembly wrapper — try anyway
            if hasattr(asm, "GetMainPart"):
                return asm
    except Exception as exc:  # noqa: BLE001
        log.debug(f"GetAssembly() failed: {exc}")

    # Strategy 2: report field "ASSEMBLY.ID" → fetch by Identifier
    try:
        asm = _fetch_assembly_by_report_field(part, "ASSEMBLY.ID")
        if asm is not None:
            return asm
    except Exception as exc:  # noqa: BLE001
        log.debug(f"_fetch_assembly_by_report_field(ASSEMBLY.ID) failed: {exc}")

    # Strategy 3: report field "ASSEMBLY_POS" — less reliable but sometimes works
    try:
        asm = _fetch_assembly_by_pos(part)
        if asm is not None:
            return asm
    except Exception as exc:  # noqa: BLE001
        log.debug(f"_fetch_assembly_by_pos failed: {exc}")

    return None


def _find_parent_assembly_from_other(obj: Any) -> Optional[Any]:
    """
    For non-Part selected objects (BoltGroup, Weld, Rebar, etc.), try to
    find a related Part and then the parent assembly.

    Strategy: use GetReportField("PART_ID") or similar to find a part, then
    call _find_parent_assembly.
    """
    # Try common report fields for the host part identifier
    for field_name in ("PART_ID", "MAIN_PART_ID", "HOST_PART_ID"):
        part_id_str = get_report_field(obj, field_name, "")
        if not part_id_str:
            continue
        try:
            from Tekla.Structures import Identifier
            from Tekla.Structures.Model import Model
            ident = Identifier(int(part_id_str))
            model = Model()
            part = model.SelectObject(ident)
            if part is None:
                continue
            Part = _import_part_type()
            if isinstance(part, Part):
                return _find_parent_assembly(part)
        except Exception:  # noqa: BLE001
            continue
    return None


def _fetch_assembly_by_report_field(part: Any, field_name: str) -> Optional[Any]:
    """Look up an assembly by a report field that returns an assembly identifier."""
    asm_id_str = get_report_field(part, field_name, "")
    if not asm_id_str:
        return None
    try:
        asm_id_int = int(asm_id_str)
    except (ValueError, TypeError):
        return None
    try:
        from Tekla.Structures import Identifier
        from Tekla.Structures.Model import Model
        ident = Identifier(asm_id_int)
        model = Model()
        asm = model.SelectObject(ident)
        if asm is None:
            return None
        Assembly = _import_assembly_type()
        if isinstance(asm, Assembly):
            return asm
        if hasattr(asm, "GetMainPart"):
            return asm
    except Exception as exc:  # noqa: BLE001
        log.debug(f"SelectObject failed for identifier {asm_id_int}: {exc}")
    return None


def _fetch_assembly_by_pos(part: Any) -> Optional[Any]:
    """Look up an assembly by its ASSEMBLY_POS report field by scanning all assemblies.

    SLOW — only used as last-resort fallback.
    """
    pos = get_report_field(part, "ASSEMBLY_POS", "")
    if not pos:
        return None
    try:
        from Tekla.Structures.Model import Model
        model = Model()
        assemblies = enumerate_assemblies(model)
        for asm in assemblies:
            if get_assembly_position(asm) == pos:
                return asm
    except Exception as exc:  # noqa: BLE001
        log.debug(f"_fetch_assembly_by_pos scan failed: {exc}")
    return None


# ----------------------------------------------------------------------
# Selection diagnostics
# ----------------------------------------------------------------------
def describe_selection(selected_objects: List[Any]) -> Dict[str, Any]:
    """
    Build a diagnostic summary of the current selection.

    Returns:
        count: int                       — total selected objects
        type_counts: Dict[str, int]      — count per .NET type name
        assembly_count: int              — resolved unique assemblies
        resolved_positions: List[str]    — assembly position strings
        skipped_count: int               — objects that couldn't resolve
        error: str
    """
    result: Dict[str, Any] = {
        "count": len(selected_objects),
        "type_counts": {},
        "assembly_count": 0,
        "resolved_positions": [],
        "skipped_count": 0,
        "error": "",
    }

    type_counts: Dict[str, int] = {}
    for obj in selected_objects:
        try:
            type_name = type(obj).__name__
        except Exception:  # noqa: BLE001
            type_name = "Unknown"
        type_counts[type_name] = type_counts.get(type_name, 0) + 1
    result["type_counts"] = type_counts

    try:
        assemblies = resolve_selection_to_assemblies(selected_objects)
        result["assembly_count"] = len(assemblies)
        result["resolved_positions"] = [get_assembly_position(a) for a in assemblies]
        result["skipped_count"] = max(0, len(selected_objects) - len(assemblies))
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
    return result


# ----------------------------------------------------------------------
# Diagnostics
# ----------------------------------------------------------------------
def run_diagnostics(model: Any) -> Dict[str, Any]:
    """
    Run a full diagnostic scan of the model and return counts.

    Returns a dict with:
      - connected: bool
      - model_path: str
      - total_objects: int
      - part_count: int
      - assembly_count: int
      - bolt_group_count: int
      - weld_count: int
      - rebar_count: int
      - error: str (empty if no error)
    """
    result: Dict[str, Any] = {
        "connected": False,
        "model_path": "",
        "total_objects": 0,
        "part_count": 0,
        "assembly_count": 0,
        "bolt_group_count": 0,
        "weld_count": 0,
        "rebar_count": 0,
        "error": "",
    }

    if model is None:
        result["error"] = "no model"
        return result

    try:
        result["connected"] = bool(model.GetConnectionStatus())
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"GetConnectionStatus failed: {exc}"
        return result

    try:
        info = model.GetInfo()
        if info is not None:
            result["model_path"] = str(info.ModelPath)
    except Exception:  # noqa: BLE001
        pass

    # Import ModelObject from the correct namespace
    try:
        ModelObject = _import_model_object_enum()
        moe = ModelObject.ModelObjectEnum
    except ImportError as exc:
        result["error"] = f"Failed to import ModelObject: {exc}"
        log.error(f"run_diagnostics: {result['error']}")
        return result

    log.info("Diagnostics: counting model objects...")
    result["total_objects"] = count_all_model_objects(model)
    log.info(f"  total_objects = {result['total_objects']}")

    result["part_count"] = count_objects_by_type(model, moe.PART)
    log.info(f"  part_count = {result['part_count']}")

    result["assembly_count"] = count_objects_by_type(model, moe.ASSEMBLY)
    log.info(f"  assembly_count = {result['assembly_count']}")

    result["bolt_group_count"] = count_objects_by_type(model, moe.BOLT_ARRAY)
    log.info(f"  bolt_group_count = {result['bolt_group_count']}")

    try:
        result["weld_count"] = count_objects_by_type(model, moe.WELD)
    except Exception:  # noqa: BLE001
        pass
    log.info(f"  weld_count = {result['weld_count']}")

    try:
        result["rebar_count"] = count_objects_by_type(model, moe.REBAR)
    except Exception:  # noqa: BLE001
        pass

    return result


__all__ = [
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
    "describe_selection",
    "run_diagnostics",
    "extract_part_info",
    "extract_bolt_group_info",
    "extract_weld_info",
    "build_assembly_info",
]
