"""
Diagnostics View.

Real-time model diagnostics panel that shows:
    - Model connection status + path
    - Total objects / parts / assemblies / bolts / welds / rebars counts
    - Current selection summary (count per type, resolved assemblies)
    - Run Diagnostics button (background thread)
    - Refresh Selection button (background thread)
    - Log of all diagnostic runs

All counts are computed in a background thread so the GUI never freezes
even when the model has thousands of objects.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.logger import get_logger
from gui.dashboard import _StatCard
from tekla.tekla_adapter import TeklaAdapter
from tekla.tekla_connection import TeklaConnection
from tekla.workers import DiagnosticsWorker, SelectionReadWorker

log = get_logger("gui.diagnostics")


class DiagnosticsView(QWidget):
    """Model diagnostics + selection inspector."""

    status_message = Signal(str)

    def __init__(
        self,
        connection: TeklaConnection,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.connection = connection
        self.adapter = TeklaAdapter(connection)
        self._diag_worker: Optional[DiagnosticsWorker] = None
        self._sel_worker: Optional[SelectionReadWorker] = None
        self._build_ui()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        title = QLabel("Diagnostics")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Real-time model diagnostics. Run a full count of objects in the "
            "connected Tekla model, and inspect the current selection to verify "
            "that the resolver correctly maps parts → assemblies."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Action row
        actions = QHBoxLayout()
        actions.setSpacing(8)

        self.run_diag_btn = QPushButton("▶ Run Full Diagnostics")
        self.run_diag_btn.setObjectName("PrimaryButton")
        self.run_diag_btn.setCursor(Qt.PointingHandCursor)
        self.run_diag_btn.setMinimumHeight(36)
        self.run_diag_btn.clicked.connect(self._on_run_diagnostics)
        actions.addWidget(self.run_diag_btn)

        self.refresh_sel_btn = QPushButton("⟳ Inspect Current Selection")
        self.refresh_sel_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_sel_btn.setMinimumHeight(36)
        self.refresh_sel_btn.clicked.connect(self._on_inspect_selection)
        actions.addWidget(self.refresh_sel_btn)

        actions.addStretch()
        layout.addLayout(actions)

        # Status label (visible during background work)
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color:#00d4aa; font-size:12px;")
        self.status_label.setVisible(False)
        layout.addWidget(self.status_label)

        # KPI row — model counts
        self.card_connected = _StatCard("Connection")
        self.card_model = _StatCard("Model Path")
        self.card_total = _StatCard("Total Objects")
        self.card_parts = _StatCard("Parts")
        self.card_assemblies = _StatCard("Assemblies")

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        for c in [self.card_connected, self.card_model, self.card_total,
                  self.card_parts, self.card_assemblies]:
            kpi_row.addWidget(c, 1)
        layout.addLayout(kpi_row)

        # Second KPI row — bolts/welds/rebar + selection count
        self.card_bolts = _StatCard("Bolt Groups")
        self.card_welds = _StatCard("Welds")
        self.card_rebar = _StatCard("Rebars")
        self.card_sel_count = _StatCard("Selected Objects")
        self.card_sel_assemblies = _StatCard("Resolved Assemblies")

        kpi_row2 = QHBoxLayout()
        kpi_row2.setSpacing(10)
        for c in [self.card_bolts, self.card_welds, self.card_rebar,
                  self.card_sel_count, self.card_sel_assemblies]:
            kpi_row2.addWidget(c, 1)
        layout.addLayout(kpi_row2)

        # Selection detail panel
        sel_group = QGroupBox("Current Selection Detail")
        sel_layout = QVBoxLayout(sel_group)
        self.sel_view = QTextEdit()
        self.sel_view.setReadOnly(True)
        self.sel_view.setMinimumHeight(120)
        self.sel_view.setPlaceholderText(
            "Click 'Inspect Current Selection' to read the Tekla selection."
        )
        sel_layout.addWidget(self.sel_view)
        layout.addWidget(sel_group)

        # Log panel
        log_group = QGroupBox("Diagnostic Log")
        log_layout = QVBoxLayout(log_group)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(180)
        log_layout.addWidget(self.log_view)
        layout.addWidget(log_group, 1)

        # Initialize KPI cards to "—"
        self._reset_cards()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _reset_cards(self) -> None:
        for card in [self.card_connected, self.card_model, self.card_total,
                     self.card_parts, self.card_assemblies, self.card_bolts,
                     self.card_welds, self.card_rebar, self.card_sel_count,
                     self.card_sel_assemblies]:
            card.set_value("—")

    def _append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_view.append(f"<span style='color:#6b7280'>{ts}</span> "
                             f"<span style='color:#e4e6eb'>{msg}</span>")

    def _set_status(self, msg: str, color: str = "#00d4aa") -> None:
        self.status_label.setText(msg)
        self.status_label.setStyleSheet(f"color:{color}; font-size:12px;")
        self.status_label.setVisible(True)
        self.status_message.emit(msg)

    def _hide_status(self) -> None:
        self.status_label.setVisible(False)

    # ------------------------------------------------------------------
    # Slots — Diagnostics
    # ------------------------------------------------------------------
    def _on_run_diagnostics(self) -> None:
        if self._diag_worker is not None and self._diag_worker.isRunning():
            log.info("Diagnostics already running")
            return

        log.info("Run Diagnostics clicked")
        self.run_diag_btn.setEnabled(False)
        self.refresh_sel_btn.setEnabled(False)
        self._set_status("Running diagnostics — counting model objects...")
        self._append_log("Run Diagnostics: starting background scan...")

        self._diag_worker = DiagnosticsWorker(self.adapter, self)
        self._diag_worker.progress.connect(self._on_diag_progress)
        self._diag_worker.finished_diagnostics.connect(self._on_diag_finished)
        self._diag_worker.failed.connect(self._on_diag_failed)
        self._diag_worker.start()

    def _on_diag_progress(self, msg: str) -> None:
        self._set_status(msg)
        self._append_log(msg)

    def _on_diag_finished(self, result: Dict[str, Any]) -> None:
        self.run_diag_btn.setEnabled(True)
        self.refresh_sel_btn.setEnabled(True)
        self._hide_status()

        connected = result.get("connected", False)
        model_path = result.get("model_path", "")
        is_mock = result.get("is_mock", False)

        # Update KPI cards
        if connected:
            self.card_connected.set_value("🟢 Connected")
        else:
            self.card_connected.set_value("🔴 Disconnected")
        self.card_model.set_value(model_path or "—")
        self.card_total.set_value(str(result.get("total_objects", 0)))
        self.card_parts.set_value(str(result.get("part_count", 0)))
        self.card_assemblies.set_value(str(result.get("assembly_count", 0)))
        self.card_bolts.set_value(str(result.get("bolt_group_count", 0)))
        self.card_welds.set_value(str(result.get("weld_count", 0)))
        self.card_rebar.set_value(str(result.get("rebar_count", 0)))

        # Log summary
        mock_tag = " (mock)" if is_mock else ""
        self._append_log(
            f"Diagnostics complete{mock_tag}: "
            f"total={result.get('total_objects', 0)}, "
            f"parts={result.get('part_count', 0)}, "
            f"assemblies={result.get('assembly_count', 0)}, "
            f"bolts={result.get('bolt_group_count', 0)}, "
            f"welds={result.get('weld_count', 0)}"
        )

        # Diagnostic insight
        assembly_count = result.get("assembly_count", 0)
        part_count = result.get("part_count", 0)
        if assembly_count == 0 and part_count > 0:
            self._append_log(
                "⚠ Assemblies = 0 but Parts > 0 — model may be using a "
                "different assembly configuration, or assemblies need to be "
                "created/numbered in Tekla."
            )
        elif assembly_count == 0 and part_count == 0:
            self._append_log(
                "⚠ Model appears to be empty (no parts, no assemblies)."
            )
        elif assembly_count > 0:
            self._append_log(
                f"✓ Found {assembly_count} assemblies — ready to use "
                "in the Assembly Browser."
            )

        if result.get("error"):
            self._append_log(f"✗ Error: {result['error']}")

        self.status_message.emit(
            f"Diagnostics: {assembly_count} assemblies, {part_count} parts"
        )

    def _on_diag_failed(self, error: str) -> None:
        self.run_diag_btn.setEnabled(True)
        self.refresh_sel_btn.setEnabled(True)
        self._set_status(f"Diagnostics failed: {error}", color="#ef4444")
        self._append_log(f"✗ Diagnostics failed: {error}")

    # ------------------------------------------------------------------
    # Slots — Selection inspection
    # ------------------------------------------------------------------
    def _on_inspect_selection(self) -> None:
        if self._sel_worker is not None and self._sel_worker.isRunning():
            log.info("Selection inspection already running")
            return

        log.info("Inspect Selection clicked")
        self.run_diag_btn.setEnabled(False)
        self.refresh_sel_btn.setEnabled(False)
        self._set_status("Reading Tekla selection...")
        self._append_log("Inspect Selection: reading current Tekla selection...")

        # We use the SelectionReadWorker but we want the raw description,
        # so we'll call adapter.describe_current_selection() in a thread.
        # Since SelectionReadWorker returns snapshots, we'll re-derive the
        # description after it finishes. But for diagnostics we want the
        # type breakdown — so we'll do it inline in a fresh worker.
        from PySide6.QtCore import QThread
        from typing import Any as _Any

        class _DescWorker(QThread):
            finished_desc = Signal(dict)
            failed = Signal(str)
            progress = Signal(str)

            def __init__(self, adapter: TeklaAdapter, parent: _Any = None) -> None:
                super().__init__(parent)
                self._adapter = adapter

            def run(self) -> None:
                try:
                    self.progress.emit("Reading selection...")
                    desc = self._adapter.describe_current_selection()
                    self.progress.emit("Selection read complete")
                    self.finished_desc.emit(desc)
                except Exception as exc:  # noqa: BLE001
                    self.failed.emit(str(exc))

        self._sel_worker = _DescWorker(self.adapter, self)
        self._sel_worker.progress.connect(self._on_sel_progress)
        self._sel_worker.finished_desc.connect(self._on_sel_finished)
        self._sel_worker.failed.connect(self._on_sel_failed)
        self._sel_worker.start()

    def _on_sel_progress(self, msg: str) -> None:
        self._set_status(msg)
        self._append_log(msg)

    def _on_sel_finished(self, desc: Dict[str, Any]) -> None:
        self.run_diag_btn.setEnabled(True)
        self.refresh_sel_btn.setEnabled(True)
        self._hide_status()

        count = desc.get("count", 0)
        type_counts = desc.get("type_counts", {})
        assembly_count = desc.get("assembly_count", 0)
        positions = desc.get("resolved_positions", [])
        skipped = desc.get("skipped_count", 0)
        is_mock = desc.get("is_mock", False)

        self.card_sel_count.set_value(str(count))
        self.card_sel_assemblies.set_value(str(assembly_count))

        # Build the detail text
        lines = []
        mock_tag = " (mock)" if is_mock else ""
        lines.append(f"<b>Selected objects</b>: {count}{mock_tag}")
        if type_counts:
            lines.append("")
            lines.append("<b>Type breakdown:</b>")
            for type_name, n in sorted(type_counts.items()):
                lines.append(f"  • {type_name}: {n}")
        lines.append("")
        lines.append(f"<b>Resolved assemblies</b>: {assembly_count}")
        if positions:
            lines.append("")
            lines.append("<b>Assembly positions</b>:")
            for pos in positions[:20]:
                lines.append(f"  • {pos}")
            if len(positions) > 20:
                lines.append(f"  ... +{len(positions) - 20} more")
        if skipped > 0:
            lines.append("")
            lines.append(f"<b>Skipped (no parent assembly)</b>: {skipped}")
        if desc.get("error"):
            lines.append("")
            lines.append(f"<b>Error</b>: {desc['error']}")

        self.sel_view.setHtml("<br>".join(lines))

        # Log summary
        if count == 0:
            self._append_log("⚠ No objects selected in Tekla")
        elif assembly_count == 0:
            self._append_log(
                f"⚠ {count} object(s) selected but 0 resolved to assemblies — "
                "check type breakdown above"
            )
        else:
            self._append_log(
                f"✓ Selection: {count} object(s) → {assembly_count} assembly(ies)"
            )

        self.status_message.emit(
            f"Selection: {count} objects → {assembly_count} assemblies"
        )

    def _on_sel_failed(self, error: str) -> None:
        self.run_diag_btn.setEnabled(True)
        self.refresh_sel_btn.setEnabled(True)
        self._set_status(f"Selection read failed: {error}", color="#ef4444")
        self._append_log(f"✗ Selection read failed: {error}")


__all__ = ["DiagnosticsView"]
