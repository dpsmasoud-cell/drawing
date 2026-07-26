"""
CLI entry point for the Tekla Smart Drawing Automation Engine.

Usage:
    python main.py                              # show status / list assemblies
    python main.py --assembly PG5/1             # analyze a specific assembly
    python main.py --assembly PG5/1 --profile plate_girder
    python main.py --list-assemblies
    python main.py --check-connection
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import get_config_manager
from core.logger import setup_logger, get_logger
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import get_connection


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tsdae",
        description="Tekla Smart Drawing Automation Engine (CLI)",
    )
    p.add_argument("--check-connection", action="store_true",
                   help="Check the live connection to Tekla Structures")
    p.add_argument("--list-assemblies", action="store_true",
                   help="List assemblies in the connected model")
    p.add_argument("--assembly", type=str, default=None,
                   help="Assembly position to analyze, e.g. PG5/1")
    p.add_argument("--profile", type=str, default=None,
                   help="Rule profile name (e.g. plate_girder)")
    p.add_argument("--json", action="store_true",
                   help="Emit machine-readable JSON where possible")
    return p


def main(argv: Optional[list[str]] = None) -> int:
    setup_logger()
    log = get_logger("cli")
    args = build_parser().parse_args(argv)

    conn = get_connection()
    info = conn.connect()
    adapter = TeklaAdapter(conn)

    if args.check_connection:
        if args.json:
            print(json.dumps({
                "status": info.status.value,
                "version": info.version,
                "model_path": info.model_path,
                "is_mock": info.is_mock,
            }, indent=2))
        else:
            log.info(f"Status:    {info.status.value}")
            log.info(f"Version:   {info.version}")
            log.info(f"Model:     {info.model_path}")
            log.info(f"Mock mode: {info.is_mock}")
        return 0 if info.status.value == "connected" else 1

    if args.list_assemblies:
        snapshots = adapter.list_assemblies()
        if args.json:
            out = []
            for s in snapshots:
                out.append({
                    "position": s.position,
                    "name": s.name,
                    "type": s.assembly_type,
                    "parts": s.part_count,
                    "bolts": s.bolt_count,
                })
            print(json.dumps(out, indent=2))
        else:
            log.info(f"Found {len(snapshots)} assemblies:")
            for s in snapshots:
                print(f"  {s.position:<10}  {s.assembly_type:<14}  parts={s.part_count:<3}  bolts={s.bolt_count}")
        return 0

    if args.assembly:
        snap = adapter.get_assembly_by_position(args.assembly)
        if snap is None:
            log.error(f"Assembly not found: {args.assembly}")
            return 2
        if args.json:
            print(json.dumps({
                "position": snap.position,
                "name": snap.name,
                "type": snap.assembly_type,
                "parts": snap.part_count,
                "bolts": snap.bolt_count,
                "bounding_box_mm": list(snap.bounding_box_mm),
            }, indent=2))
        else:
            log.info(f"Assembly: {snap.position}")
            log.info(f"Name:     {snap.name}")
            log.info(f"Type:     {snap.assembly_type}")
            log.info(f"Parts:    {snap.part_count}")
            log.info(f"Bolts:    {snap.bolt_count}")
            log.info(f"BBox mm:  {snap.bounding_box_mm}")

        if args.profile:
            cfg = get_config_manager()
            profile = cfg.profile(args.profile)
            if not profile:
                log.error(f"Profile not found: {args.profile}")
                return 3
            log.info(f"Profile '{args.profile}' loaded — paper={profile.get('paper_size')}, scale={profile.get('scale')}")
        return 0

    # Default: print help
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
