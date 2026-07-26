"""
Configuration loader for the Tekla Smart Drawing Automation Engine.
Reads JSON config files from the /config directory.
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, Optional

from core.logger import get_logger

log = get_logger("config")

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
PROFILES_DIR = CONFIG_DIR / "profiles"


class ConfigManager:
    """Loads and caches JSON config files. Provides typed access helpers."""

    def __init__(self, config_dir: Path = CONFIG_DIR) -> None:
        self.config_dir = config_dir
        self.profiles_dir = config_dir / "profiles"
        self._cache: Dict[str, Any] = {}

    def load_json(self, path: Path) -> Dict[str, Any]:
        cache_key = str(path)
        if cache_key in self._cache:
            return deepcopy(self._cache[cache_key])

        if not path.exists():
            log.warning(f"Config file not found: {path}")
            return {}

        try:
            with path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._cache[cache_key] = data
            return deepcopy(data)
        except (OSError, json.JSONDecodeError) as exc:
            log.error(f"Failed to load config {path}: {exc}")
            return {}

    def app_config(self) -> Dict[str, Any]:
        return self.load_json(self.config_dir / "app_config.json")

    def default_rules(self) -> Dict[str, Any]:
        return self.load_json(self.config_dir / "default_rules.json")

    def profile(self, name: str) -> Dict[str, Any]:
        path = self.profiles_dir / f"{name}.json"
        return self.load_json(path)

    def list_profiles(self) -> list[str]:
        if not self.profiles_dir.exists():
            return []
        return sorted(p.stem for p in self.profiles_dir.glob("*.json"))

    def get(self, dotted_key: str, default: Any = None) -> Any:
        """Access nested config via dotted path, e.g. 'tekla.dll_path'."""
        data = self.app_config()
        current: Any = data
        for part in dotted_key.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return default
        return current

    def set(self, dotted_key: str, value: Any) -> None:
        """Set a nested key in app_config and persist to disk."""
        data = self.app_config()
        parts = dotted_key.split(".")
        current = data
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = value
        self._cache[str(self.config_dir / "app_config.json")] = data
        self._save_app_config(data)

    def _save_app_config(self, data: Dict[str, Any]) -> None:
        path = self.config_dir / "app_config.json"
        try:
            with path.open("w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
        except OSError as exc:
            log.error(f"Failed to save app config: {exc}")


# Module-level singleton
_config_manager: Optional[ConfigManager] = None


def get_config_manager() -> ConfigManager:
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager
