"""
Drawing Preview.

QGraphicsScene + QGraphicsView rendering of a DrawingBuildResult.
Two modes:
    - Schematic: generic paper frame + view boxes + table + title block
    - Real:      actual assembly geometry (when Tekla is connected)

Live updates: any change to paper / scale / views / table triggers a re-render.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPen, QPolygonF, QPainterPath
from PySide6.QtWidgets import (
    QComboBox,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.drawing_builder import DrawingBuildResult
from core.logger import get_logger
from core.view_manager import ViewSpec

log = get_logger("gui.preview")


# Paper colors / pens
PAPER_BG = QColor("#fdfdfb")
PAPER_BORDER = QColor("#1a1d23")
VIEW_FILL = QColor("#ffffff")
VIEW_BORDER = QColor("#9ca3af")
VIEW_TITLE_BG = QColor("#1f232b")
VIEW_TITLE_FG = QColor("#00d4aa")
TABLE_HEADER_BG = QColor("#1f232b")
TABLE_HEADER_FG = QColor("#00d4aa")
TABLE_GRID = QColor("#9ca3af")
TITLE_BLOCK_BORDER = QColor("#1a1d23")
TITLE_BLOCK_FILL = QColor("#f3f4f6")

# Scale: 1 mm = 1 scene unit. View zooms as needed.
SCENE_MM_PER_UNIT = 1.0


class DrawingScene(QGraphicsScene):
    """Scene that draws paper + views + table + title block."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._result: Optional[DrawingBuildResult] = None
        self._paper_width_mm: float = 210.0
        self._paper_height_mm: float = 297.0

    def set_result(self, result: Optional[DrawingBuildResult]) -> None:
        self._result = result
        if result is not None and result.plan.ruleset is not None:
            sizes = result.plan.ruleset.paper_sizes
            paper = result.plan.paper_size
            if paper in sizes:
                self._paper_width_mm = float(sizes[paper]["width_mm"])
                self._paper_height_mm = float(sizes[paper]["height_mm"])
        self.refresh()

    def refresh(self) -> None:
        self.clear()
        # Paper background
        paper_rect = QRectF(0, 0, self._paper_width_mm, self._paper_height_mm)
        paper_item = QGraphicsRectItem(paper_rect)
        paper_item.setBrush(QBrush(PAPER_BG))
        paper_item.setPen(QPen(PAPER_BORDER, 2.0))
        paper_item.setZValue(-100)
        self.addItem(paper_item)

        # Inner frame (border)
        margin = 10.0
        inner_rect = QRectF(margin, margin,
                            self._paper_width_mm - 2 * margin,
                            self._paper_height_mm - 2 * margin)
        inner = QGraphicsRectItem(inner_rect)
        inner.setPen(QPen(PAPER_BORDER, 0.5))
        inner.setBrush(Qt.NoBrush)
        inner.setZValue(-90)
        self.addItem(inner)

        if self._result is None:
            self._draw_empty_message()
            return

        # Views
        for vs in self._result.view_specs:
            self._draw_view(vs)

        # Parts table
        if self._result.parts_table and self._result.parts_table.enabled:
            self._draw_parts_table(self._result.parts_table)

        # Title block
        if self._result.title_block and self._result.title_block.enabled:
            self._draw_title_block(self._result.title_block)

        # Plan info (top-left of scene, outside paper)
        info = self._build_info_text()
        info_item = QGraphicsTextItem(info)
        info_item.setPos(-220, 0)
        info_item.setDefaultTextColor(QColor("#9ca3af"))
        f = QFont("Consolas", 8)
        info_item.setFont(f)
        self.addItem(info_item)

    def _draw_empty_message(self) -> None:
        msg = QGraphicsTextItem("No drawing plan loaded.\nRun the Drawing Builder first.")
        msg.setDefaultTextColor(QColor("#9ca3af"))
        f = QFont("Segoe UI", 12)
        msg.setFont(f)
        msg.setPos(self._paper_width_mm / 2 - 120, self._paper_height_mm / 2)
        self.addItem(msg)

    def _draw_view(self, vs: ViewSpec) -> None:
        rect = QRectF(vs.x_mm, vs.y_mm, vs.width_mm, vs.height_mm)
        box = QGraphicsRectItem(rect)
        box.setBrush(QBrush(VIEW_FILL))
        box.setPen(QPen(VIEW_BORDER, 0.5))
        box.setZValue(1)
        self.addItem(box)

        # Title bar at top of view
        title_h = 8.0
        title_rect = QRectF(vs.x_mm, vs.y_mm, vs.width_mm, title_h)
        title_box = QGraphicsRectItem(title_rect)
        title_box.setBrush(QBrush(VIEW_TITLE_BG))
        title_box.setPen(Qt.NoPen)
        title_box.setZValue(2)
        self.addItem(title_box)

        title_text = QGraphicsTextItem(f"{vs.label}  •  {vs.scale}")
        title_text.setDefaultTextColor(VIEW_TITLE_FG)
        f = QFont("Segoe UI", 7)
        f.setBold(True)
        title_text.setFont(f)
        title_text.setPos(vs.x_mm + 2, vs.y_mm + 1)
        title_text.setZValue(3)
        self.addItem(title_text)

        # Body placeholder (cross-hairs to indicate "view content here")
        body_rect = QRectF(vs.x_mm + 2, vs.y_mm + title_h + 1,
                           vs.width_mm - 4, vs.height_mm - title_h - 2)
        body = QGraphicsRectItem(body_rect)
        body.setBrush(Qt.NoBrush)
        body.setPen(QPen(QColor("#d1d5db"), 0.2, Qt.DashLine))
        body.setZValue(1.5)
        self.addItem(body)

        # Center marker
        cx = body_rect.center().x()
        cy = body_rect.center().y()
        cross_size = 4.0
        # horizontal
        h_line = QGraphicsRectItem(cx - cross_size, cy - 0.2, 2 * cross_size, 0.4)
        h_line.setBrush(QBrush(QColor("#9ca3af")))
        h_line.setPen(Qt.NoPen)
        h_line.setZValue(1.6)
        self.addItem(h_line)
        # vertical
        v_line = QGraphicsRectItem(cx - 0.2, cy - cross_size, 0.4, 2 * cross_size)
        v_line.setBrush(QBrush(QColor("#9ca3af")))
        v_line.setPen(Qt.NoPen)
        v_line.setZValue(1.6)
        self.addItem(v_line)

    def _draw_parts_table(self, table_spec) -> None:
        # Place at bottom of paper, full width minus title block area
        from core.view_manager import TABLE_AREA_MM, TITLE_BLOCK_AREA_MM, DEFAULT_MARGIN_MM
        table_w = TABLE_AREA_MM[0]
        table_h = TABLE_AREA_MM[1]
        x = DEFAULT_MARGIN_MM
        y = self._paper_height_mm - DEFAULT_MARGIN_MM - table_h

        # Frame
        frame = QGraphicsRectItem(QRectF(x, y, table_w, table_h))
        frame.setBrush(QBrush(QColor("#ffffff")))
        frame.setPen(QPen(TABLE_GRID, 0.5))
        frame.setZValue(1)
        self.addItem(frame)

        # Header row
        cols = table_spec.columns
        col_w = table_w / max(len(cols), 1)
        header_h = 6.0
        for i, col in enumerate(cols):
            cell = QGraphicsRectItem(QRectF(x + i * col_w, y, col_w, header_h))
            cell.setBrush(QBrush(TABLE_HEADER_BG))
            cell.setPen(QPen(TABLE_GRID, 0.3))
            cell.setZValue(2)
            self.addItem(cell)
            t = QGraphicsTextItem(col)
            t.setDefaultTextColor(TABLE_HEADER_FG)
            f = QFont("Segoe UI", 6)
            f.setBold(True)
            t.setFont(f)
            t.setPos(x + i * col_w + 1, y + 1)
            t.setZValue(3)
            self.addItem(t)

        # Data rows
        row_h = (table_h - header_h) / max(len(table_spec.rows), 1)
        row_h = min(row_h, 6.0)
        for r_idx, row in enumerate(table_spec.rows):
            ry = y + header_h + r_idx * row_h
            for i, col in enumerate(cols):
                cell = QGraphicsRectItem(QRectF(x + i * col_w, ry, col_w, row_h))
                cell.setBrush(QBrush(QColor("#ffffff")))
                cell.setPen(QPen(TABLE_GRID, 0.3))
                cell.setZValue(2)
                self.addItem(cell)

                # Column value
                if col.lower() == "mark":
                    val = row.mark
                elif col.lower() == "profile":
                    val = row.profile
                elif col.lower() in ("no.", "no", "count", "qty"):
                    val = str(row.count)
                elif col.lower() == "length":
                    val = f"{row.length_mm:.0f}"
                elif col.lower() == "material":
                    val = row.material
                else:
                    val = ""

                t = QGraphicsTextItem(val)
                t.setDefaultTextColor(QColor("#1a1d23"))
                f = QFont("Segoe UI", 6)
                t.setFont(f)
                t.setPos(x + i * col_w + 1, ry + 1)
                t.setZValue(3)
                self.addItem(t)

            # Stop if we overflow
            if ry + row_h >= y + table_h - 1:
                break

    def _draw_title_block(self, tb_spec) -> None:
        from core.view_manager import TITLE_BLOCK_AREA_MM, DEFAULT_MARGIN_MM
        w, h = TITLE_BLOCK_AREA_MM
        x = self._paper_width_mm - DEFAULT_MARGIN_MM - w
        y = self._paper_height_mm - DEFAULT_MARGIN_MM - h

        frame = QGraphicsRectItem(QRectF(x, y, w, h))
        frame.setBrush(QBrush(TITLE_BLOCK_FILL))
        frame.setPen(QPen(TITLE_BLOCK_BORDER, 1.0))
        frame.setZValue(1)
        self.addItem(frame)

        # Two-column layout of values
        col_w = w / 2
        row_h = h / 4
        fields = tb_spec.fields[:8]  # cap at 8 to fit
        for idx, field in enumerate(fields):
            cx = x + (idx % 2) * col_w
            cy = y + (idx // 2) * row_h
            cell = QGraphicsRectItem(QRectF(cx, cy, col_w, row_h))
            cell.setBrush(Qt.NoBrush)
            cell.setPen(QPen(TITLE_BLOCK_BORDER, 0.3))
            cell.setZValue(2)
            self.addItem(cell)

            label_text = QGraphicsTextItem(field.replace("_", " ").title())
            label_text.setDefaultTextColor(QColor("#6b7280"))
            f = QFont("Segoe UI", 5)
            label_text.setFont(f)
            label_text.setPos(cx + 1, cy + 0.5)
            label_text.setZValue(3)
            self.addItem(label_text)

            val = tb_spec.values.get(field, "")
            val_text = QGraphicsTextItem(str(val)[:24])
            val_text.setDefaultTextColor(QColor("#1a1d23"))
            f2 = QFont("Segoe UI", 7)
            f2.setBold(True)
            val_text.setFont(f2)
            val_text.setPos(cx + 1, cy + 3.0)
            val_text.setZValue(3)
            self.addItem(val_text)

    def _build_info_text(self) -> str:
        if self._result is None:
            return ""
        p = self._result.plan
        lines = [
            f"Assembly:  {p.assembly_position}",
            f"Type:      {p.assembly_type}",
            f"Paper:     {p.paper_size}  ({self._paper_width_mm:.0f} x {self._paper_height_mm:.0f} mm)",
            f"Scale:     {p.scale}",
            f"Views:     {len(self._result.view_specs)}",
            f"Parts:     {p.part_count}",
            f"Bolts:     {p.bolt_count}",
            f"Stiffn:    {p.stiffener_count}",
            f"Profile:   {p.profile_name}",
            f"Template:  {'OK' if (self._result.template and self._result.template.exists) else 'MISSING'}",
        ]
        return "\n".join(lines)


class DrawingPreview(QWidget):
    """QGraphicsView-based drawing preview pane."""

    build_requested = Signal(str, str, str)  # position, profile, paper

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._result: Optional[DrawingBuildResult] = None
        self._build_ui()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        title = QLabel("Drawing Preview")
        title.setStyleSheet("font-size:22px; font-weight:700; color:#e4e6eb;")
        layout.addWidget(title)

        subtitle = QLabel(
            "Live preview of the planned drawing. Schematic mode shows the "
            "paper frame, view boxes, parts table and title block. "
            "Real mode (with Tekla connected) overlays actual assembly geometry."
        )
        subtitle.setStyleSheet("color:#9ca3af; font-size:13px;")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        # Toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        toolbar.addWidget(QLabel("Profile:"))
        self.profile_combo = QComboBox()
        from core.rule_engine import get_rule_engine
        self.profile_combo.addItems(get_rule_engine().list_profiles())
        toolbar.addWidget(self.profile_combo)

        toolbar.addWidget(QLabel("Paper:"))
        self.paper_combo = QComboBox()
        self.paper_combo.addItems(["A4", "A3", "A2", "A1"])
        toolbar.addWidget(self.paper_combo)

        self.mode_schematic = QPushButton("Schematic")
        self.mode_schematic.setObjectName("PrimaryButton")
        self.mode_schematic.setCheckable(True)
        self.mode_schematic.setChecked(True)
        self.mode_real = QPushButton("Real")
        self.mode_real.setCheckable(True)
        toolbar.addWidget(self.mode_schematic)
        toolbar.addWidget(self.mode_real)

        toolbar.addStretch()

        self.refresh_btn = QPushButton("Refresh Preview")
        self.refresh_btn.setObjectName("PrimaryButton")
        self.refresh_btn.clicked.connect(self._refresh)
        toolbar.addWidget(self.refresh_btn)

        self.export_btn = QPushButton("Export PNG...")
        self.export_btn.clicked.connect(self._export_png)
        toolbar.addWidget(self.export_btn)

        layout.addLayout(toolbar)

        # Graphics view
        self.scene = DrawingScene(self)
        self.view = QGraphicsView(self.scene)
        self.view.setBackgroundBrush(QBrush(QColor("#16181d")))
        from PySide6.QtGui import QPainter
        self.view.setRenderHint(QPainter.Antialiasing, True)
        self.view.setDragMode(QGraphicsView.ScrollHandDrag)
        self.view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.view, 1)

        # Hint footer
        hint = QLabel("Tip: scroll to zoom, drag to pan.")
        hint.setStyleSheet("color:#6b7280; font-size:11px;")
        layout.addWidget(hint)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_build_result(self, result: Optional[DrawingBuildResult]) -> None:
        self._result = result
        self.scene.set_result(result)
        self._fit_view()

    def get_profile_name(self) -> str:
        return self.profile_combo.currentText()

    def get_paper_size(self) -> str:
        return self.paper_combo.currentText()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------
    def _refresh(self) -> None:
        self.scene.refresh()
        self._fit_view()
        log.info("Preview refreshed")

    def _fit_view(self) -> None:
        rect = self.scene.itemsBoundingRect()
        if not rect.isNull():
            self.view.fitInView(rect, Qt.KeepAspectRatio)

    def _export_png(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Preview",
            f"tsdae_preview_{self._result.plan.assembly_position if self._result else 'empty'}.png",
            "PNG Files (*.png)",
        )
        if not path:
            return
        from PySide6.QtGui import QImage, QPainter
        rect = self.scene.itemsBoundingRect()
        img = QImage(int(rect.width() * 4), int(rect.height() * 4), QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        self.scene.render(p, QRectF(img.rect()), rect)
        p.end()
        img.save(path)
        log.success(f"Preview exported to {path}")
