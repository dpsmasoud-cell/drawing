"""
Background worker for Tekla model queries.

Keeps the GUI responsive when enumerating thousands of assemblies or
running diagnostics against a live Tekla model.

Uses QThread + signals so the GUI thread never blocks on Tekla API calls.
"""
from __future__ import annotations

from typing import Any, List, Optional

from PySide6.QtCore import QThread, Signal

from core.logger import get_logger
from tekla.tekla_adapter import AssemblySnapshot, TeklaAdapter

log = get_logger("tekla.worker")


class AssemblyLoadWorker(QThread):
    """
    Background thread that calls adapter.list_assemblies() and emits the
    result list (or an error message) when done.

    Usage:
        worker = AssemblyLoadWorker(adapter)
        worker.finished_assemblies.connect(self._on_loaded)
        worker.failed.connect(self._on_failed)
        worker.start()
    """

    finished_assemblies = Signal(list)   # List[AssemblySnapshot]
    failed = Signal(str)                 # error message
    progress = Signal(str)               # status text

    def __init__(self, adapter: TeklaAdapter, parent: Optional[Any] = None) -> None:
        super().__init__(parent)
        self._adapter = adapter

    def run(self) -> None:
        try:
            self.progress.emit("Querying Tekla model...")
            snapshots = self._adapter.list_assemblies()
            self.progress.emit(f"Loaded {len(snapshots)} assemblies")
            self.finished_assemblies.emit(snapshots)
        except Exception as exc:  # noqa: BLE001
            log.error(f"AssemblyLoadWorker failed: {exc}")
            self.failed.emit(str(exc))


class SelectionReadWorker(QThread):
    """
    Background thread that reads the current Tekla selection and resolves
    it to assemblies.
    """

    finished_selection = Signal(list)   # List[AssemblySnapshot]
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, adapter: TeklaAdapter, parent: Optional[Any] = None) -> None:
        super().__init__(parent)
        self._adapter = adapter

    def run(self) -> None:
        try:
            self.progress.emit("Reading Tekla selection...")
            snaps = self._adapter.get_current_selection()
            self.progress.emit(f"Resolved {len(snaps)} assembly(ies)")
            self.finished_selection.emit(snaps)
        except Exception as exc:  # noqa: BLE001
            log.error(f"SelectionReadWorker failed: {exc}")
            self.failed.emit(str(exc))


class DiagnosticsWorker(QThread):
    """
    Background thread that runs model diagnostics (counting objects).
    """

    finished_diagnostics = Signal(dict)  # diagnostics dict
    failed = Signal(str)
    progress = Signal(str)

    def __init__(self, adapter: TeklaAdapter, parent: Optional[Any] = None) -> None:
        super().__init__(parent)
        self._adapter = adapter

    def run(self) -> None:
        try:
            self.progress.emit("Running diagnostics...")
            result = self._adapter.run_diagnostics()
            self.progress.emit("Diagnostics complete")
            self.finished_diagnostics.emit(result)
        except Exception as exc:  # noqa: BLE001
            log.error(f"DiagnosticsWorker failed: {exc}")
            self.failed.emit(str(exc))


__all__ = [
    "AssemblyLoadWorker",
    "SelectionReadWorker",
    "DiagnosticsWorker",
]
