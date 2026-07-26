"""
Tekla Structures 2024 connection manager.

Uses pythonnet (clr) to load the Tekla Open API DLLs from a configurable path.
If Tekla or pythonnet is not available in the runtime environment, the manager
falls back to a Mock mode so the rest of the application remains usable for
GUI / config / preview / rule-engine testing.

Notes on Tekla 2024 API:
- Tekla.Structures.dll
- Tekla.Structures.Model.dll
- Tekla.Structures.Drawing.dll
- Connection is verified via Model.GetConnectionStatus()
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from core.config import get_config_manager
from core.logger import get_logger

log = get_logger("tekla.connection")


class TeklaStatus(str, Enum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    UNKNOWN = "unknown"


@dataclass
class TeklaConnectionInfo:
    status: TeklaStatus = TeklaStatus.UNKNOWN
    version: str = ""
    model_path: str = ""
    dll_path: str = ""
    is_mock: bool = False
    error: str = ""
    connected_at: float = 0.0


class TeklaConnection:
    """Manages the live connection to a running Tekla Structures instance."""

    # Names of the core Tekla Open API assemblies
    REQUIRED_ASSEMBLIES = (
        "Tekla.Structures",
        "Tekla.Structures.Model",
        "Tekla.Structures.Drawing",
    )

    def __init__(self) -> None:
        self._info = TeklaConnectionInfo()
        self._model: Any = None
        self._clr: Any = None
        self._loaded_assemblies: list[str] = []

    @property
    def info(self) -> TeklaConnectionInfo:
        return self._info

    @property
    def is_connected(self) -> bool:
        return self._info.status == TeklaStatus.CONNECTED

    @property
    def is_mock(self) -> bool:
        return self._info.is_mock

    @property
    def model(self) -> Any:
        return self._model

    # ------------------------------------------------------------------
    # Connection lifecycle
    # ------------------------------------------------------------------
    def connect(self) -> TeklaConnectionInfo:
        """Attempt to connect to a running Tekla Structures 2024 instance."""
        cfg = get_config_manager()
        dll_path = cfg.get("tekla.dll_path", "")
        use_mock = cfg.get("tekla.use_mock_when_unavailable", True)
        timeout = int(cfg.get("tekla.connection_timeout_sec", 10))

        self._info = TeklaConnectionInfo(dll_path=dll_path)

        try:
            self._load_clr()
            self._load_assemblies(dll_path)
            self._open_model(timeout)
            self._info.status = TeklaStatus.CONNECTED
            self._info.connected_at = time.time()
            log.success(
                f"Connected to Tekla Structures {self._info.version} "
                f"model={self._info.model_path}"
            )
        except Exception as exc:  # noqa: BLE001
            log.warning(f"Tekla connection failed: {exc}")
            if use_mock:
                self._enable_mock(dll_path, str(exc))
            else:
                self._info.status = TeklaStatus.DISCONNECTED
                self._info.error = str(exc)

        return self._info

    def disconnect(self) -> None:
        self._model = None
        self._info = TeklaConnectionInfo()
        log.info("Tekla connection closed")

    def check_connection(self) -> TeklaConnectionInfo:
        """Re-verify the live status without fully re-initializing."""
        if self._info.is_mock:
            return self._info

        if self._model is None:
            return self.connect()

        try:
            status = self._model.GetConnectionStatus()
            if status:
                self._info.status = TeklaStatus.CONNECTED
            else:
                self._info.status = TeklaStatus.DISCONNECTED
        except Exception as exc:  # noqa: BLE001
            self._info.status = TeklaStatus.DISCONNECTED
            self._info.error = str(exc)

        return self._info

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _load_clr(self) -> None:
        try:
            import clr  # type: ignore[import-not-found]
            self._clr = clr
        except ImportError as exc:
            raise RuntimeError(
                "pythonnet (clr) is not installed. "
                "Run `pip install pythonnet`."
            ) from exc

    def _load_assemblies(self, dll_path: str) -> None:
        if not dll_path or not Path(dll_path).exists():
            raise RuntimeError(
                f"Tekla DLL path does not exist: {dll_path}. "
                "Configure 'tekla.dll_path' in config/app_config.json."
            )

        # Add the DLL directory to sys.path and PYTHONPATH so pythonnet can resolve
        # dependent assemblies.
        if dll_path not in sys.path:
            sys.path.append(dll_path)
        os.environ["PATH"] = dll_path + os.pathsep + os.environ.get("PATH", "")

        for asm in self.REQUIRED_ASSEMBLIES:
            try:
                # pythonnet accepts the assembly name without .dll extension
                self._clr.AddReference(asm)
                self._loaded_assemblies.append(asm)
                log.info(f"Loaded assembly: {asm}")
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(
                    f"Failed to load Tekla assembly '{asm}' from {dll_path}: {exc}"
                ) from exc

    def _open_model(self, timeout: int) -> None:
        from Tekla.Structures.Model import Model  # type: ignore[import-not-found]

        model = Model()
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if model.GetConnectionStatus():
                    self._model = model
                    self._info.version = self._read_tekla_version(model)
                    self._info.model_path = self._read_model_path(model)
                    return
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)

        raise RuntimeError(
            "Timed out waiting for an open Tekla Structures model."
        )

    def _read_tekla_version(self, model: Any) -> str:
        try:
            from Tekla.Structures import TeklaStructuresInfo  # type: ignore[import-not-found]
            return TeklaStructuresInfo.GetCurrentProgramVersion()
        except Exception:  # noqa: BLE001
            return "2024"

    def _read_model_path(self, model: Any) -> str:
        try:
            info = model.GetInfo()
            return str(info.ModelPath)
        except Exception:  # noqa: BLE001
            return ""

    # ------------------------------------------------------------------
    # Mock fallback
    # ------------------------------------------------------------------
    def _enable_mock(self, dll_path: str, reason: str) -> None:
        from tekla.mock_adapter import MockTeklaModel

        self._model = MockTeklaModel()
        self._info = TeklaConnectionInfo(
            status=TeklaStatus.CONNECTED,
            version="2024 (Mock)",
            model_path="<mock-model>",
            dll_path=dll_path,
            is_mock=True,
            error=reason,
        )
        log.warning(
            "Running in MOCK mode - Tekla runtime unavailable. "
            f"Reason: {reason}"
        )


# Module-level singleton
_connection: Optional[TeklaConnection] = None


def get_connection() -> TeklaConnection:
    global _connection
    if _connection is None:
        _connection = TeklaConnection()
    return _connection
