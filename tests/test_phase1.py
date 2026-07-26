"""
Phase 1 smoke tests - verify config loading + mock adapter + CLI plumbing.

Run with:
    pytest tests/test_phase1.py -v
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.config import ConfigManager
from tekla.mock_adapter import MockTeklaModel, MockAssembly
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection, TeklaStatus


# ----------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------
def test_config_app_config_loads():
    cfg = ConfigManager()
    data = cfg.app_config()
    assert "tekla" in data
    assert "dll_path" in data["tekla"]
    assert "default_paper" in data["drawing"]


def test_config_default_rules_loads():
    cfg = ConfigManager()
    rules = cfg.default_rules()
    assert "view_rules" in rules
    assert "FRONT" in rules["view_rules"]
    assert rules["paper_sizes"]["A4"]["width_mm"] == 210


def test_config_profiles_present():
    cfg = ConfigManager()
    profiles = cfg.list_profiles()
    assert "plate_girder" in profiles
    assert "column" in profiles
    assert "rafter" in profiles
    assert "wallpost" in profiles
    assert "joist" in profiles


def test_config_dotted_get():
    cfg = ConfigManager()
    assert cfg.get("tekla.use_mock_when_unavailable") is True
    assert cfg.get("nonexistent.key", "fallback") == "fallback"


# ----------------------------------------------------------------------
# Mock adapter
# ----------------------------------------------------------------------
def test_mock_model_seeds_assemblies():
    model = MockTeklaModel()
    assemblies = model.get_assemblies()
    assert len(assemblies) >= 5
    positions = [a.position for a in assemblies]
    assert "PG5/1" in positions
    assert "CL_12/1" in positions


def test_mock_assembly_types():
    model = MockTeklaModel()
    by_pos = {a.position: a for a in model.get_assemblies()}
    assert by_pos["PG5/1"].assembly_type == "PLATE_GIRDER"
    assert by_pos["CL_12/1"].assembly_type == "COLUMN"
    assert by_pos["RF_8/1"].assembly_type == "RAFTER"
    assert by_pos["WP_22/1"].assembly_type == "WALLPOST"
    assert by_pos["J3/1"].assembly_type == "JOIST"


def test_mock_plate_girder_parts_count():
    model = MockTeklaModel()
    pg = model.get_assembly_by_position("PG5/1")
    assert pg is not None
    # 1 main web + 1 secondary web + 4 FP + 6 FG + 8 ST + 4 NU = 24
    assert len(pg.parts) == 24
    assert any(p.is_main_part for p in pg.parts)


def test_mock_unknown_prefix_present():
    """XZ123 should appear so the QA / unknown-prefix manager can be tested."""
    model = MockTeklaModel()
    asm = model.get_assembly_by_position("XZ123")
    assert asm is not None
    assert asm.assembly_type == "UNKNOWN"


# ----------------------------------------------------------------------
# Connection + adapter
# ----------------------------------------------------------------------
def test_tekla_connection_falls_back_to_mock():
    """Without real Tekla installed, connect() should fall back to Mock."""
    conn = TeklaConnection()
    info = conn.connect()
    assert info.status == TeklaStatus.CONNECTED
    assert info.is_mock is True
    assert conn.model is not None


def test_tekla_adapter_lists_assemblies_in_mock():
    conn = TeklaConnection()
    conn.connect()
    adapter = TeklaAdapter(conn)
    snapshots = adapter.list_assemblies()
    assert len(snapshots) > 0
    pg = next((s for s in snapshots if s.position == "PG5/1"), None)
    assert pg is not None
    assert pg.assembly_type == "PLATE_GIRDER"
    assert pg.part_count == 24


def test_tekla_adapter_get_by_position():
    conn = TeklaConnection()
    conn.connect()
    adapter = TeklaAdapter(conn)
    snap = adapter.get_assembly_by_position("CL_12/1")
    assert snap is not None
    assert snap.assembly_type == "COLUMN"


def test_tekla_adapter_missing_position_returns_none():
    conn = TeklaConnection()
    conn.connect()
    adapter = TeklaAdapter(conn)
    assert adapter.get_assembly_by_position("NOT_HERE") is None
