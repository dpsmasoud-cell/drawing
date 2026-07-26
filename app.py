"""
GUI entry point for the Tekla Smart Drawing Automation Engine.

Usage:
    python app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make sure the project root is on sys.path so `core`, `gui`, `tekla` packages import cleanly.
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication

from core.logger import setup_logger
from gui.main_window import MainWindow


def main() -> int:
    log = setup_logger()
    log.info("Starting TSDAE GUI...")

    app = QApplication(sys.argv)
    app.setApplicationName("TSDAE")
    app.setOrganizationName("TSDAE")
    app.setApplicationVersion("1.0.0")

    window = MainWindow()
    window.show()

    log.success("GUI ready")
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
