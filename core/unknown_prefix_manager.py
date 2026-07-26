"""
Unknown Prefix Manager.

When the Part Classifier encounters a prefix it doesn't recognize
(e.g. "XZ123"), the Unknown Prefix Manager:
    - Records the prefix
    - Suggests one of three actions:
        1. Treat as NU (Other) — keep part mark as NU/{number}
        2. Ignore — skip QA warning for this prefix
        3. Create New Rule — add the prefix to a custom rule file

The manager persists decisions to config/profiles/unknown_prefixes.json
so they survive across sessions.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.config import CONFIG_DIR
from core.logger import get_logger

log = get_logger("core.unknown_prefix")


PERSIST_PATH = CONFIG_DIR / "unknown_prefixes.json"


class UnknownPrefixAction(str, Enum):
    TREAT_AS_NU = "treat_as_nu"
    IGNORE = "ignore"
    CREATE_RULE = "create_rule"
    PENDING = "pending"  # not yet decided


@dataclass
class UnknownPrefixEntry:
    prefix: str
    action: UnknownPrefixAction = UnknownPrefixAction.PENDING
    decided_at: str = ""
    sample_part: str = ""
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "prefix": self.prefix,
            "action": self.action.value,
            "decided_at": self.decided_at,
            "sample_part": self.sample_part,
            "notes": self.notes,
        }


@dataclass
class UnknownPrefixReport:
    entries: List[UnknownPrefixEntry] = field(default_factory=list)
    pending_count: int = 0
    treat_as_nu_count: int = 0
    ignore_count: int = 0
    create_rule_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entries": [e.to_dict() for e in self.entries],
            "pending_count": self.pending_count,
            "treat_as_nu_count": self.treat_as_nu_count,
            "ignore_count": self.ignore_count,
            "create_rule_count": self.create_rule_count,
        }


class UnknownPrefixManager:
    """Manages decisions for unknown part prefixes."""

    def __init__(self, persist_path: Path = PERSIST_PATH) -> None:
        self.persist_path = persist_path
        self._decisions: Dict[str, UnknownPrefixEntry] = {}
        self._load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if not self.persist_path.exists():
            return
        try:
            with self.persist_path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            for entry_data in data.get("entries", []):
                entry = UnknownPrefixEntry(
                    prefix=entry_data.get("prefix", ""),
                    action=UnknownPrefixAction(entry_data.get("action", "pending")),
                    decided_at=entry_data.get("decided_at", ""),
                    sample_part=entry_data.get("sample_part", ""),
                    notes=entry_data.get("notes", ""),
                )
                self._decisions[entry.prefix] = entry
            log.info(f"Loaded {len(self._decisions)} unknown-prefix decisions")
        except (OSError, json.JSONDecodeError) as exc:
            log.warning(f"Failed to load unknown-prefix decisions: {exc}")

    def _save(self) -> None:
        try:
            self.persist_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "entries": [e.to_dict() for e in self._decisions.values()],
            }
            with self.persist_path.open("w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
        except OSError as exc:
            log.error(f"Failed to save unknown-prefix decisions: {exc}")

    # ------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------
    def record_prefix(self, prefix: str, sample_part: str = "") -> UnknownPrefixEntry:
        """Record an unknown prefix if not already known."""
        if prefix in self._decisions:
            # Update sample part if provided
            if sample_part and not self._decisions[prefix].sample_part:
                self._decisions[prefix].sample_part = sample_part
            return self._decisions[prefix]

        entry = UnknownPrefixEntry(
            prefix=prefix,
            action=UnknownPrefixAction.PENDING,
            sample_part=sample_part,
        )
        self._decisions[prefix] = entry
        self._save()
        log.info(f"Recorded unknown prefix: {prefix} (sample: {sample_part})")
        return entry

    def set_action(self, prefix: str, action: UnknownPrefixAction, notes: str = "") -> None:
        """Set the action for a prefix and persist."""
        if prefix not in self._decisions:
            self.record_prefix(prefix)
        entry = self._decisions[prefix]
        entry.action = action
        entry.notes = notes
        from datetime import datetime
        entry.decided_at = datetime.now().isoformat()
        self._save()
        log.info(f"Set action for prefix '{prefix}': {action.value}")

    def get_action(self, prefix: str) -> UnknownPrefixAction:
        """Return the decided action for a prefix (or PENDING)."""
        if prefix not in self._decisions:
            return UnknownPrefixAction.PENDING
        return self._decisions[prefix].action

    def list_entries(self) -> List[UnknownPrefixEntry]:
        return list(self._decisions.values())

    def report(self) -> UnknownPrefixReport:
        """Build a summary report of all known unknown-prefix decisions."""
        report = UnknownPrefixReport()
        for entry in self._decisions.values():
            report.entries.append(entry)
            if entry.action == UnknownPrefixAction.PENDING:
                report.pending_count += 1
            elif entry.action == UnknownPrefixAction.TREAT_AS_NU:
                report.treat_as_nu_count += 1
            elif entry.action == UnknownPrefixAction.IGNORE:
                report.ignore_count += 1
            elif entry.action == UnknownPrefixAction.CREATE_RULE:
                report.create_rule_count += 1
        # Sort by prefix for stable output
        report.entries.sort(key=lambda e: e.prefix)
        return report

    def clear(self) -> None:
        """Clear all decisions (use with caution)."""
        self._decisions.clear()
        self._save()
        log.warning("Cleared all unknown-prefix decisions")


__all__ = [
    "PERSIST_PATH",
    "UnknownPrefixAction",
    "UnknownPrefixEntry",
    "UnknownPrefixReport",
    "UnknownPrefixManager",
]
