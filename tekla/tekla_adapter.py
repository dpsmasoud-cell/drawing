"""
Unified adapter that hides whether we are talking to a real Tekla model
or to the MockTeklaModel.

The rest of the application should ONLY use this adapter. It never imports
`Tekla.Structures.*` directly — that responsibility lives in
`tekla/model_query.py`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.domain_model import AssemblyInfo, BoltGroupInfo, PartInfo, WeldInfo
from core.logger import get_logger
from core.part_classifier import PartClassifier, get_classifier
from tekla import model_query
from tekla.tekla_connection import TeklaConnection, get_connection

log = get_logger("tekla.adapter")


@dataclass
class AssemblySnapshot:
    """Plain-Python snapshot of an assembly used throughout the app."""
    identifier: str
    position: str           # e.g. "PG5/1"
    name: str
    prefix: str
    number: int
    assembly_type: str
    part_count: int
    bolt_count: int
    bounding_box_mm: Tuple[float, float, float]
    raw: Any                # underlying Tekla/Mock object for deeper inspection
    # Extended fields (populated for real Tekla; empty defaults for mock)
    main_part_name: str = ""
    main_part_profile: str = ""
    main_part_material: str = ""
    main_part_length_mm: float = 0.0
    assembly_weight_kg: float = 0.0
    weld_count: int = 0
    is_mock: bool = False


class TeklaAdapter:
    """High-level facade exposed to GUI / Drawing Planner / Rule Engine."""

    def __init__(self, connection: Optional[TeklaConnection] = None) -> None:
        self.connection = connection or get_connection()
        self._classifier: PartClassifier = get_classifier()

    @property
    def is_mock(self) -> bool:
        return self.connection.is_mock

    # ------------------------------------------------------------------
    # Read model
    # ------------------------------------------------------------------
    def list_assemblies(self) -> List[AssemblySnapshot]:
        """Return snapshots for all assemblies in the connected model."""
        model = self.connection.model
        if model is None:
            log.warning("list_assemblies: no model connected")
            return []

        log.info(
            f"Refreshing assembly list (model={self.connection.info.model_path}, "
            f"mock={self.is_mock})"
        )

        if self._is_mock_model(model):
            return self._list_mock_assemblies(model)

        return self._list_real_assemblies(model)

    def get_assembly_by_position(self, position: str) -> Optional[AssemblySnapshot]:
        """Find a single assembly by its position string (e.g. 'PG5/1')."""
        model = self.connection.model
        if model is None:
            return None

        if self._is_mock_model(model):
            for asm in model.get_assemblies():
                if getattr(asm, "position", None) == position:
                    return self._snapshot_mock(asm)
            return None

        # Real Tekla: enumerate and match
        for asm in model_query.enumerate_assemblies(model):
            pos = model_query.get_assembly_position(asm)
            if pos == position:
                return self._snapshot_real(asm)
        return None

    def get_assembly_by_identifier(self, identifier: str) -> Optional[AssemblySnapshot]:
        """Find a single assembly by its Tekla identifier."""
        model = self.connection.model
        if model is None:
            return None

        if self._is_mock_model(model):
            for asm in model.get_assemblies():
                if getattr(asm, "identifier", None) == identifier:
                    return self._snapshot_mock(asm)
            return None

        # Real Tekla: enumerate and match identifier
        for asm in model_query.enumerate_assemblies(model):
            if model_query.get_assembly_identifier(asm) == identifier:
                return self._snapshot_real(asm)
        return None

    def get_current_selection(self) -> List[AssemblySnapshot]:
        """
        Read the current Tekla selection and return resolved assemblies.

        Handles: directly-selected Assembly, selected Part (main or
        secondary), multiple parts from the same assembly, multiple
        assemblies.
        """
        model = self.connection.model
        if model is None:
            return []

        if self._is_mock_model(model):
            selected = model.get_selected_assemblies()
            return [self._snapshot_mock(a) for a in selected]

        # Real Tekla
        log.info("Reading Tekla current selection")
        selected_objects = model_query.enumerate_selected_objects(model)
        if not selected_objects:
            log.warning("No objects selected in Tekla")
            return []

        log.info(f"Resolving {len(selected_objects)} selected object(s) to assemblies")
        assemblies = model_query.resolve_selection_to_assemblies(selected_objects)
        if not assemblies:
            log.warning("Selection contained no parts or assemblies")
            return []

        snapshots = [self._snapshot_real(asm) for asm in assemblies]
        log.info(f"Resolved to {len(snapshots)} unique assembly(ies)")
        for snap in snapshots:
            log.info(f"  • {snap.position} ({snap.assembly_type})")
        return snapshots

    def describe_current_selection(self) -> Dict[str, Any]:
        """
        Build a diagnostic description of the current Tekla selection.

        Returns counts per object type plus the list of resolved assembly
        positions. Useful for the Diagnostics panel.
        """
        model = self.connection.model
        if model is None:
            return {
                "count": 0,
                "type_counts": {},
                "assembly_count": 0,
                "resolved_positions": [],
                "skipped_count": 0,
                "error": "no model",
            }

        if self._is_mock_model(model):
            selected = model.get_selected_assemblies()
            return {
                "count": len(selected),
                "type_counts": {"MockAssembly": len(selected)},
                "assembly_count": len(selected),
                "resolved_positions": [getattr(a, "position", "") for a in selected],
                "skipped_count": 0,
                "error": "",
                "is_mock": True,
            }

        selected_objects = model_query.enumerate_selected_objects(model)
        return model_query.describe_selection(selected_objects)

    # ------------------------------------------------------------------
    # Full AssemblyInfo (detailed domain model)
    # ------------------------------------------------------------------
    def get_assembly_info(self, position: str) -> Optional[AssemblyInfo]:
        """
        Build a complete AssemblyInfo dataclass for the assembly at the
        given position. This is the rich domain model used by the Assembly
        Analyzer and downstream engines.

        For mock mode, builds from MockAssembly data.
        For real Tekla, calls model_query.build_assembly_info.
        """
        model = self.connection.model
        if model is None:
            return None

        if self._is_mock_model(model):
            return self._build_mock_assembly_info(position)

        # Real Tekla
        for asm in model_query.enumerate_assemblies(model):
            pos = model_query.get_assembly_position(asm)
            if pos == position:
                return self._build_real_assembly_info(asm)
        return None

    def get_assembly_info_for_snapshot(self, snap: AssemblySnapshot) -> Optional[AssemblyInfo]:
        """Convenience: build AssemblyInfo from a previously-fetched snapshot."""
        if snap.is_mock:
            return self._build_mock_assembly_info(snap.position)
        if snap.raw is not None:
            return self._build_real_assembly_info(snap.raw)
        return None

    def _build_mock_assembly_info(self, position: str) -> Optional[AssemblyInfo]:
        """Build AssemblyInfo from a MockAssembly."""
        model = self.connection.model
        if model is None:
            return None
        for asm in model.get_assemblies():
            if getattr(asm, "position", None) != position:
                continue
            return self._mock_to_assembly_info(asm)
        return None

    def _mock_to_assembly_info(self, asm: Any) -> AssemblyInfo:
        """Convert a MockAssembly to an AssemblyInfo."""
        parts = list(getattr(asm, "parts", []) or [])
        bolts = list(getattr(asm, "bolts", []) or [])
        position = getattr(asm, "position", "")

        # Classify using the prefix
        cls = self._classifier.classify_assembly(position)
        prefix, number = self._split_prefix_number(position)

        main_part: Optional[PartInfo] = None
        secondaries: List[PartInfo] = []
        for p in parts:
            pi = PartInfo(
                identifier=getattr(p, "identifier", ""),
                name=getattr(p, "name", ""),
                position=getattr(p, "name", ""),
                prefix=getattr(p, "prefix", ""),
                number=getattr(p, "number", 0),
                profile=getattr(p, "profile", ""),
                material=getattr(p, "material", ""),
                length_mm=getattr(p, "length_mm", 0.0),
                width_mm=getattr(p, "width_mm", 0.0),
                height_mm=getattr(p, "height_mm", 0.0),
                is_main_part=getattr(p, "is_main_part", False),
                raw=p,
            )
            # Parse plate profile for mock parts
            if pi.profile and pi.profile.upper().startswith("PL"):
                w, t = model_query._parse_plate_profile(pi.profile)
                pi.width_mm = w
                pi.thickness_mm = t
            if pi.is_main_part and main_part is None:
                main_part = pi
            else:
                secondaries.append(pi)

        bolt_groups: List[BoltGroupInfo] = []
        for b in bolts:
            bolt_groups.append(BoltGroupInfo(
                identifier=getattr(b, "identifier", ""),
                diameter_mm=float(getattr(b, "diameter_mm", 0.0)),
                grade=getattr(b, "grade", "8.8"),
                bolt_type=getattr(b, "bolt_type", ""),
                count=int(getattr(b, "count", 0)),
                raw=b,
            ))

        return AssemblyInfo(
            identifier=getattr(asm, "identifier", ""),
            position=position,
            name=getattr(asm, "name", position),
            prefix=prefix,
            number=number,
            assembly_type=cls.category.value,
            main_part=main_part,
            secondary_parts=secondaries,
            bolt_groups=bolt_groups,
            bounding_box_mm=tuple(getattr(asm, "bounding_box_mm", (0.0, 0.0, 0.0))),
            is_mock=True,
            raw=asm,
        )

    def _build_real_assembly_info(self, asm: Any) -> AssemblyInfo:
        """Build AssemblyInfo from a real Tekla Assembly object."""
        info = model_query.build_assembly_info(asm, is_mock=False)
        # Apply classifier
        cls = self._classifier.classify_assembly(info.position)
        info.assembly_type = cls.category.value
        return info

    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------
    def run_diagnostics(self) -> Dict[str, Any]:
        """
        Run a diagnostic scan of the model.

        Returns counts of total objects, parts, assemblies, bolts, welds.
        For mock mode, returns mock-based counts.
        """
        model = self.connection.model
        if model is None:
            return {
                "connected": False,
                "model_path": "",
                "error": "no model",
            }

        if self._is_mock_model(model):
            assemblies = model.get_assemblies()
            return {
                "connected": True,
                "is_mock": True,
                "model_path": self.connection.info.model_path,
                "total_objects": sum(len(a.parts) + len(a.bolts) + 1 for a in assemblies),
                "part_count": sum(len(a.parts) for a in assemblies),
                "assembly_count": len(assemblies),
                "bolt_group_count": sum(len(a.bolts) for a in assemblies),
                "weld_count": 0,
                "rebar_count": 0,
                "error": "",
            }

        return model_query.run_diagnostics(model)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _is_mock_model(model: Any) -> bool:
        """Detect whether the model object is our MockTeklaModel.

        Uses isinstance on the actual class to avoid false positives from
        MagicMock or other duck-typed objects.
        """
        from tekla.mock_adapter import MockTeklaModel
        return isinstance(model, MockTeklaModel)

    def _list_mock_assemblies(self, model: Any) -> List[AssemblySnapshot]:
        snaps = [self._snapshot_mock(asm) for asm in model.get_assemblies()]
        log.info(f"Loaded {len(snaps)} assemblies (mock mode)")
        return snaps

    def _list_real_assemblies(self, model: Any) -> List[AssemblySnapshot]:
        log.info("Querying Tekla model for assemblies...")
        try:
            assemblies = model_query.enumerate_assemblies(model)
        except Exception as exc:  # noqa: BLE001
            log.error(f"enumerate_assemblies failed: {exc}")
            return []

        if not assemblies:
            log.warning(
                "No assemblies found in model. Run Diagnostics to verify "
                "the model contains parts/assemblies."
            )
            return []

        log.info(f"Found {len(assemblies)} assemblies, building snapshots...")
        snapshots: List[AssemblySnapshot] = []
        for asm in assemblies:
            try:
                snap = self._snapshot_real(asm)
                snapshots.append(snap)
            except Exception as exc:  # noqa: BLE001
                ident = model_query.get_assembly_identifier(asm)
                log.error(f"Failed to snapshot assembly {ident}: {exc}")
        log.info(f"Loaded {len(snapshots)} assemblies")
        return snapshots

    def _snapshot_mock(self, asm: Any) -> AssemblySnapshot:
        parts = list(getattr(asm, "parts", []) or [])
        bolts = list(getattr(asm, "bolts", []) or [])
        position = getattr(asm, "position", "")
        prefix = getattr(asm, "prefix", "")
        number = int(getattr(asm, "number", 0) or 0)
        # Classify using the prefix
        cls = self._classifier.classify_assembly(position)
        return AssemblySnapshot(
            identifier=getattr(asm, "identifier", ""),
            position=position,
            name=getattr(asm, "name", ""),
            prefix=prefix,
            number=number,
            assembly_type=cls.category.value,
            part_count=len(parts),
            bolt_count=sum(b.count for b in bolts),
            bounding_box_mm=tuple(getattr(asm, "bounding_box_mm", (0.0, 0.0, 0.0))),
            raw=asm,
            main_part_name=parts[0].name if parts and parts[0].is_main_part else "",
            main_part_profile=parts[0].profile if parts and parts[0].is_main_part else "",
            main_part_material=parts[0].material if parts and parts[0].is_main_part else "",
            main_part_length_mm=parts[0].length_mm if parts and parts[0].is_main_part else 0.0,
            assembly_weight_kg=0.0,
            weld_count=0,
            is_mock=True,
        )

    def _snapshot_real(self, asm: Any) -> AssemblySnapshot:
        """Build a snapshot from a real Tekla Assembly object."""
        identifier = model_query.get_assembly_identifier(asm)
        position = model_query.get_assembly_position(asm)
        name = model_query.get_assembly_name(asm)

        # If position is empty, try to get it from the assembly's Name
        # as a last resort (some Tekla configurations don't populate ASSEMBLY_POS
        # until numbering is done)
        if not position:
            position = name or f"ASSEMBLY_{identifier}"
            log.debug(
                f"ASSEMBLY_POS was empty, using fallback: position='{position}'"
            )

        # If name is empty, use position as name
        if not name:
            name = position

        # Parse prefix and number from position
        prefix, number = self._split_prefix_number(position)

        # Classify assembly type from prefix
        cls = self._classifier.classify_assembly(position)
        assembly_type = cls.category.value

        # Log classification result for debugging
        if cls.is_unknown:
            log.warning(
                f"Unknown assembly prefix: '{prefix}' (position='{position}')"
            )

        # Count parts and bolts
        part_count = model_query.count_parts(asm)
        bolt_count = model_query.count_bolts(asm)
        weld_count = model_query.count_welds(asm)

        # Bounding box
        bbox = model_query.get_bounding_box_mm(asm)

        # Main part info
        main_info = model_query.get_main_part_info(asm)

        # Weight
        weight = model_query.get_assembly_weight(asm)

        return AssemblySnapshot(
            identifier=identifier,
            position=position,
            name=name,
            prefix=prefix,
            number=number,
            assembly_type=assembly_type,
            part_count=part_count,
            bolt_count=bolt_count,
            bounding_box_mm=bbox,
            raw=asm,
            main_part_name=main_info["name"],
            main_part_profile=main_info["profile"],
            main_part_material=main_info["material"],
            main_part_length_mm=main_info["length_mm"],
            assembly_weight_kg=weight,
            weld_count=weld_count,
            is_mock=False,
        )

    @staticmethod
    def _split_prefix_number(position: str) -> Tuple[str, int]:
        """
        Split 'PG5/1' → ('PG', 5).
        The sub-id after '/' is discarded; only the main number matters
        for classification.
        """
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


__all__ = ["AssemblySnapshot", "TeklaAdapter"]
