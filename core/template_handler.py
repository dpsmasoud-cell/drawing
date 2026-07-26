"""
Template Handler.

Loads Tekla .tpl templates for Assembly Drawing and Single Part Drawing.
Provides safe fallback when templates are missing so the GUI never crashes.

Tekla 2024 API summary:
    - Tekla.Structures.Drawing.Drawing.SetTemplateFile(string)
    - Template path is relative to the model's template directory or absolute.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from core.config import get_config_manager
from core.logger import get_logger

log = get_logger("core.templates")


@dataclass
class TemplateInfo:
    name: str
    path: Path
    exists: bool
    size_bytes: int = 0
    error: str = ""


class TemplateHandler:
    """Loads + validates Tekla template files."""

    def __init__(self) -> None:
        self.cfg = get_config_manager()

    def get_assembly_template(self) -> TemplateInfo:
        path_str = self.cfg.get("templates.assembly_template", "")
        return self._resolve(path_str, "assembly_template")

    def get_single_part_template(self) -> TemplateInfo:
        path_str = self.cfg.get("templates.single_part_template", "")
        return self._resolve(path_str, "single_part_template")

    def set_assembly_template(self, path: str) -> None:
        self.cfg.set("templates.assembly_template", path)
        log.info(f"Assembly template path set: {path}")

    def set_single_part_template(self, path: str) -> None:
        self.cfg.set("templates.single_part_template", path)
        log.info(f"Single part template path set: {path}")

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------
    def _resolve(self, path_str: str, name: str) -> TemplateInfo:
        if not path_str:
            log.warning(f"Template '{name}' not configured")
            return TemplateInfo(name=name, path=Path(""), exists=False,
                                error="not configured")

        # Treat relative paths as project-relative
        path = Path(path_str)
        if not path.is_absolute():
            project_root = Path(__file__).resolve().parent.parent
            path = project_root / path

        if not path.exists():
            log.warning(f"Template '{name}' file not found: {path}")
            return TemplateInfo(name=name, path=path, exists=False,
                                error=f"file not found: {path}")

        size = path.stat().st_size
        log.info(f"Template '{name}' loaded: {path} ({size} bytes)")
        return TemplateInfo(name=name, path=path, exists=True, size_bytes=size)

    # ------------------------------------------------------------------
    # Tekla live application
    # ------------------------------------------------------------------
    def apply_to_tekla(self, drawing: Any, template_info: TemplateInfo) -> bool:
        """
        Apply the template to a Tekla drawing.

        TODO: adjust to Tekla 2024 API - use drawing.SetTemplateFile(template_info.path.name)
        """
        if not template_info.exists:
            log.warning(f"Cannot apply missing template: {template_info.name}")
            return False
        try:
            # drawing.SetTemplateFile(template_info.path.name)
            log.warning(
                "apply_to_tekla() not yet wired to live Tekla API - "
                "use # TODO: adjust to Tekla 2024 API in production."
            )
            return True
        except Exception as exc:  # noqa: BLE001
            log.error(f"Failed to apply template {template_info.name}: {exc}")
            return False


__all__ = ["TemplateInfo", "TemplateHandler"]
