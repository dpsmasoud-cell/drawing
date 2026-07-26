"""
Application log panel - docks at the bottom of the main window.
Subscribes to the global logger and renders messages with color-coded levels.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QTextCursor, QTextCharFormat, QColor, QFont
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.logger import SuccessLevelFilter, get_logger


LEVEL_COLORS = {
    "DEBUG": "#6b7280",
    "INFO": "#9ca3af",
    "SUCCESS": "#00d4aa",
    "WARNING": "#f59e0b",
    "ERROR": "#ef4444",
    "CRITICAL": "#ef4444",
}


class _QtLogHandler:
    """Lightweight in-memory handler that pushes records into the panel."""

    def __init__(self, panel: "LogPanel") -> None:
        self._panel = panel

    def handle(self, record) -> None:  # noqa: D401
        try:
            self._panel.append_record(record)
        except RuntimeError:
            # Widget may have been destroyed during shutdown
            pass


class LogPanel(QWidget):
    """Bottom-docked log viewer with export support."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("LogPanel")
        self._handler = _QtLogHandler(self)
        self._buffer: list[str] = []
        self._build_ui()
        self._attach_logger()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("Log")
        title.setStyleSheet("color:#9ca3af; font-weight:600; font-size:11px; letter-spacing:1px; text-transform:uppercase;")
        header.addWidget(title)
        header.addStretch()

        self.level_label = QLabel("All Levels")
        self.level_label.setStyleSheet("color:#6b7280; font-size:11px;")
        header.addWidget(self.level_label)

        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("GhostButton")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._on_clear)
        header.addWidget(clear_btn)

        export_btn = QPushButton("Export...")
        export_btn.setObjectName("GhostButton")
        export_btn.setCursor(Qt.PointingHandCursor)
        export_btn.clicked.connect(self._on_export)
        header.addWidget(export_btn)

        layout.addLayout(header)

        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setObjectName("LogView")
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        self.view.setFont(font)
        layout.addWidget(self.view, 1)

    def _attach_logger(self) -> None:
        logger = get_logger()
        # Bridge standard logging.Handler to our handler
        import logging

        class _Bridge(logging.Handler):
            def __init__(self, target: _QtLogHandler) -> None:
                super().__init__()
                self._target = target

            def emit(self, record: logging.LogRecord) -> None:
                self._target.handle(record)

        logger.addHandler(_Bridge(self._handler))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @Slot(object)
    def append_record(self, record) -> None:
        ts = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        level = record.levelname
        color = LEVEL_COLORS.get(level, "#9ca3af")
        msg = record.getMessage()

        line = f"{ts} {level:<7} {msg}"
        self._buffer.append(line)

        # Cap in-memory buffer
        if len(self._buffer) > 5000:
            self._buffer = self._buffer[-5000:]

        html = (
            f"<span style='color:#6b7280'>{ts}</span> "
            f"<span style='color:{color}; font-weight:600'>{level}</span> "
            f"<span style='color:#e4e6eb'>{_escape(msg)}</span>"
        )
        cursor = self.view.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertHtml(html + "<br>")
        self.view.setTextCursor(cursor)
        self.view.ensureCursorVisible()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _on_clear(self) -> None:
        self.view.clear()
        self._buffer.clear()

    def _on_export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Log",
            f"tsdae_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
            "Text Files (*.txt);;All Files (*.*)",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(self._buffer))
        except OSError as exc:
            self.append_record(_make_record("ERROR", f"Failed to export log: {exc}"))


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _make_record(level: str, msg: str):
    import logging
    return logging.LogRecord(
        name="tsdae.ui",
        level=getattr(logging, level, logging.INFO),
        pathname=__file__,
        lineno=0,
        msg=msg,
        args=None,
        exc_info=None,
    )
