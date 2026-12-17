"""RobotCanvas: draws the robot, its workspace and the ink, and turns mouse input into requests.

Rendering is split into layers, bottom to top:

1. static  - background, grid, axes, workspace, singularity, legend
             → rendered once into a cached QPixmap; rebuilt only when the view
               (zoom/pan/size) or the theme changes
2. ink     - the trail the pen has drawn (QPainterPath in world coordinates,
             grown point by point, drawn with the world transform)
3. robot   - links, joints, motor angle arcs, pen tip (a handful of shapes)
4. overlay - smoothing "string", unreachable target, hover read-out,
             recording / playback badge

The recorded path ("ghost") is part of the static layer: it only changes when a
new take is recorded or loaded.

Moving the pen therefore only repaints layers 2-4 on top of a cached image.
"""

import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
    QResizeEvent,
    QTransform,
    QWheelEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from ...mechanics.robot import Point
from ..recording import MotionState, Sample
from ..smoothing import PenSmoother
from ..theme import Theme
from ..view_model import Pose, RobotViewModel
from .transform import ViewTransform, nice_step
from .workspace import reachable_area, singular_boundary

CORNER_RADIUS: float = 16.0
PEN_GRAB_RADIUS_PX: float = 18.0
ZOOM_PER_WHEEL_STEP: float = 1.0015  # per 1/8 degree of wheel rotation
NUDGE_MM: dict[str, float] = {"fine": 0.1, "normal": 1.0, "coarse": 10.0}


class RobotCanvas(QWidget):
    viewChanged = Signal(float)  # scale [px/mm]
    hoverChanged = Signal(object)  # world Point | None

    def __init__(
        self,
        view_model: RobotViewModel,
        theme: Theme,
        smoother: PenSmoother | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.vm = view_model
        self.theme = theme
        self.smoother = smoother or PenSmoother(view_model, parent=self)
        self.view = ViewTransform()
        self.show_workspace = True
        self.show_singularity = True
        self.show_ghost = True

        self._ghost_ink = QPainterPath()  # recorded strokes with ink
        self._ghost_travel = QPainterPath()  # recorded moves without ink
        self._motion_state = MotionState.IDLE
        self._motion_progress: tuple[float, float] = (0.0, 0.0)

        self._workspace: QPainterPath = reachable_area(view_model.robot)
        self._singularity: QPainterPath = singular_boundary(view_model.robot)
        self._ink = QPainterPath()
        self._ink_new_stroke = True
        self._static_cache: QPixmap | None = None
        self._fitted = False

        self._hover: QPointF | None = None  # screen position of the mouse
        self._drag: str | None = None  # "pen" | "pan"
        self._drag_offset: Point = (0.0, 0.0)  # pen - cursor in world mm, keeps the grab point
        self._last_mouse: QPointF = QPointF()
        self._space_held = False
        self._view_animation: QVariantAnimation | None = None

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 260)
        self.setCursor(Qt.CursorShape.CrossCursor)

        view_model.poseChanged.connect(self._on_pose_changed)
        view_model.targetChanged.connect(lambda _: self.update())
        view_model.trailPointAdded.connect(self._on_trail_point)
        view_model.trailCleared.connect(self._on_trail_cleared)
        view_model.inkChanged.connect(self._on_ink_changed)

    # ------------------------------------------------------------ public API
    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self._invalidate_static()

    def set_layer_visible(self, layer: str, visible: bool) -> None:
        if layer == "workspace":
            self.show_workspace = visible
        elif layer == "singularity":
            self.show_singularity = visible
        elif layer == "ghost":
            self.show_ghost = visible
        self._invalidate_static()

    def set_ghost(self, samples: tuple[Sample, ...]) -> None:
        """Show a recorded take as a faint path (solid = ink, dotted = travel)."""
        self._ghost_ink, self._ghost_travel = QPainterPath(), QPainterPath()
        for a, b in zip(samples, samples[1:]):
            path = self._ghost_ink if b.ink else self._ghost_travel
            if path.elementCount() == 0 or path.currentPosition() != QPointF(a.x, a.y):
                path.moveTo(QPointF(a.x, a.y))
            path.lineTo(QPointF(b.x, b.y))
        self._invalidate_static()

    def set_motion_status(self, state: MotionState, position: float, duration: float) -> None:
        self._motion_state = state
        self._motion_progress = (position, duration)
        self.update()

    def fit_view(self, animate: bool = True) -> None:
        """Show the whole workspace."""
        rect = self._workspace.boundingRect()
        target = ViewTransform(self.width(), self.height())
        target.fit(rect.left(), rect.top(), rect.right(), rect.bottom(), margin_px=56)
        if not animate or not self.isVisible():
            self.view.scale, self.view.center_x, self.view.center_y = (
                target.scale,
                target.center_x,
                target.center_y,
            )
            self._view_changed()
            return
        self._animate_view_to(target.scale, target.center_x, target.center_y)

    def zoom(self, factor: float) -> None:
        self.view.zoom_at(self.width() / 2, self.height() / 2, factor)
        self._view_changed()

    # ------------------------------------------------------------ vm signals
    def _on_pose_changed(self, _pose: Pose) -> None:
        self.update()

    def _on_trail_point(self, point: Point) -> None:
        # Note: QPainterPath.isEmpty() is still True after a lone moveTo, so count elements
        if self._ink_new_stroke or self._ink.elementCount() == 0:
            self._ink.moveTo(QPointF(*point))
            self._ink_new_stroke = False
        else:
            self._ink.lineTo(QPointF(*point))
        self.update()

    def _on_trail_cleared(self) -> None:
        self._ink = QPainterPath()
        self._ink_new_stroke = True
        self.update()

    def _on_ink_changed(self, enabled: bool) -> None:
        if enabled:
            self._ink_new_stroke = True

    # ------------------------------------------------------------- painting
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(0, 0, self._static_layer())
        painter.setClipPath(self._frame_path())
        self._paint_ink(painter)
        self._paint_smoothing(painter)
        self._paint_robot(painter)
        self._paint_target(painter)
        self._paint_hover(painter)
        self._paint_motion_badge(painter)

    def _frame_path(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), CORNER_RADIUS, CORNER_RADIUS)
        return path

    def _world_transform(self) -> QTransform:
        v = self.view
        dx = v.width / 2 - v.center_x * v.scale
        dy = v.height / 2 + v.center_y * v.scale
        return QTransform(v.scale, 0, 0, -v.scale, dx, dy)

    def _screen(self, point: Point) -> QPointF:
        return QPointF(*self.view.to_screen(*point))

    def _invalidate_static(self) -> None:
        self._static_cache = None
        self.update()

    def _view_changed(self) -> None:
        self._invalidate_static()
        self.viewChanged.emit(self.view.scale)

    def _static_layer(self) -> QPixmap:
        dpr = self.devicePixelRatioF()
        if (
            self._static_cache is not None
            and self._static_cache.devicePixelRatio() == dpr
            and self._static_cache.size() == self.size() * dpr
        ):
            return self._static_cache
        pixmap = QPixmap(self.size() * dpr)
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = self.theme
        frame = self._frame_path()
        painter.fillPath(frame, t.color("surface"))
        painter.setClipPath(frame)
        self._paint_grid(painter)
        self._paint_workspace(painter)
        self._paint_ghost(painter)
        self._paint_legend(painter)
        painter.setClipping(False)
        painter.setPen(QPen(t.color("border"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)  # the legend leaves a brush set
        painter.drawPath(frame)
        painter.end()
        self._static_cache = pixmap
        return pixmap

    def _paint_grid(self, painter: QPainter) -> None:
        t, v = self.theme, self.view
        minor = nice_step(14 / v.scale)  # minor lines at least ~14 px apart
        major = minor * 5
        x0, y0, x1, y1 = v.world_rect()

        def lines(step: float, color: QColor) -> None:
            painter.setPen(QPen(color, 1))
            x = math.floor(x0 / step) * step
            while x <= x1:
                sx = round(v.to_screen(x, 0)[0]) + 0.5
                painter.drawLine(QPointF(sx, 0), QPointF(sx, v.height))
                x += step
            y = math.floor(y0 / step) * step
            while y <= y1:
                sy = round(v.to_screen(0, y)[1]) + 0.5
                painter.drawLine(QPointF(0, sy), QPointF(v.width, sy))
                y += step

        lines(minor, t.color("grid_minor"))
        lines(major, t.color("grid_major"))

        # Axes through the origin (motor 1)
        painter.setPen(QPen(t.color("axis"), 1))
        ox, oy = v.to_screen(0, 0)
        painter.drawLine(QPointF(ox, 0), QPointF(ox, v.height))
        painter.drawLine(QPointF(0, oy), QPointF(v.width, oy))

        # Tick labels on major lines, along the bottom and left edges
        painter.setFont(_font(8))
        painter.setPen(t.color("text_muted"))
        x = math.floor(x0 / major) * major
        while x <= x1:
            sx = v.to_screen(x, 0)[0]
            if 28 < sx < v.width - 20:
                painter.drawText(
                    QRectF(sx - 30, v.height - 22, 60, 16), Qt.AlignmentFlag.AlignCenter, f"{x:g}"
                )
            x += major
        y = math.floor(y0 / major) * major
        while y <= y1:
            sy = v.to_screen(0, y)[1]
            if 16 < sy < v.height - 30:
                painter.drawText(
                    QRectF(8, sy - 8, 40, 16),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{y:g}",
                )
            y += major
        painter.drawText(QRectF(v.width - 48, v.height - 22, 40, 16), Qt.AlignmentFlag.AlignRight, "mm")

    def _paint_workspace(self, painter: QPainter) -> None:
        t = self.theme
        painter.save()
        painter.setTransform(self._world_transform(), True)
        if self.show_workspace:
            painter.fillPath(self._workspace, t.color("accent", 0.07))
            outline = QPen(t.color("accent", 0.45), 1.25)
            outline.setCosmetic(True)
            painter.strokePath(self._workspace, outline)
        if self.show_singularity:
            dashed = QPen(t.color("text_muted", 0.7), 1.25, Qt.PenStyle.DashLine)
            dashed.setCosmetic(True)
            painter.strokePath(self._singularity, dashed)
        painter.restore()

    def _paint_legend(self, painter: QPainter) -> None:
        t = self.theme
        items: list[tuple[str, QPen | QBrush]] = []
        if self.show_workspace:
            items.append(("Reachable", QBrush(t.color("accent", 0.35))))
        if self.show_singularity:
            items.append(("Singularity", QPen(t.color("text_muted"), 1.5, Qt.PenStyle.DashLine)))
        items.append(("Ink", QPen(t.color("ink"), 2)))
        if self.show_ghost and not (self._ghost_ink.isEmpty() and self._ghost_travel.isEmpty()):
            items.append(("Recorded", QPen(t.color("accent", 0.6), 1.6)))

        font = _font(8)
        metrics = QFontMetricsF(font)
        width = sum(26 + metrics.horizontalAdvance(text) + 14 for text, _ in items) + 6
        box = QRectF(14, 14, width, 26)
        painter.setPen(QPen(t.color("border"), 1))
        painter.setBrush(t.color("surface_alt", 0.92))
        painter.drawRoundedRect(box, 13, 13)
        painter.setFont(font)
        x = box.left() + 12
        cy = box.center().y()
        for text, style in items:
            if isinstance(style, QBrush):
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(style)
                painter.drawRoundedRect(QRectF(x, cy - 5, 16, 10), 3, 3)
            else:
                painter.setPen(style)
                painter.drawLine(QPointF(x, cy), QPointF(x + 16, cy))
            painter.setPen(t.color("text_muted"))
            painter.drawText(QPointF(x + 22, cy + metrics.ascent() / 2 - 1), text)
            x += 26 + metrics.horizontalAdvance(text) + 14

    def _paint_ghost(self, painter: QPainter) -> None:
        if not self.show_ghost or (self._ghost_ink.isEmpty() and self._ghost_travel.isEmpty()):
            return
        painter.save()
        painter.setTransform(self._world_transform(), True)
        solid = QPen(self.theme.color("accent", 0.45), 1.6)
        solid.setCosmetic(True)
        solid.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.strokePath(self._ghost_ink, solid)
        dotted = QPen(self.theme.color("accent", 0.35), 1.2, Qt.PenStyle.DotLine)
        dotted.setCosmetic(True)
        painter.strokePath(self._ghost_travel, dotted)
        painter.restore()

    def _paint_smoothing(self, painter: QPainter) -> None:
        """While smoothing is active, show the 'string' between the pen and where it is heading."""
        target = self.smoother.target
        if target is None or self._drag != "pen":
            return
        pen_tip = self._screen(self.vm.pose.end_point)
        spot = self._screen(target)
        if (spot - pen_tip).manhattanLength() < 3:
            return
        painter.setPen(
            QPen(self.theme.color("accent", 0.5), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        )
        painter.drawLine(pen_tip, spot)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(spot, 5, 5)

    def _paint_motion_badge(self, painter: QPainter) -> None:
        """Top-right badge: ● REC 0:03.2 while recording, ▶ progress while playing."""
        state = self._motion_state
        if state is MotionState.IDLE:
            return
        t = self.theme
        position, duration = self._motion_progress
        if state is MotionState.RECORDING:
            text, token = f"REC  {_clock_text(position)}", "danger"
        else:
            text, token = f"▶  {_clock_text(position)} / {_clock_text(duration)}", "accent"
        font = _font(9, bold=True)
        metrics = QFontMetricsF(font)
        box = QRectF(0, 0, metrics.horizontalAdvance(text) + 40, 28)
        box.moveTopRight(QPointF(self.width() - 14, 14))
        painter.setPen(QPen(t.color(token, 0.6), 1))
        painter.setBrush(t.color("surface_alt", 0.95))
        painter.drawRoundedRect(box, 14, 14)
        dot = QPointF(box.left() + 16, box.center().y())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(t.color(token))
        painter.drawEllipse(dot, 4.5, 4.5)
        painter.setFont(font)
        painter.setPen(t.color("text"))
        painter.drawText(
            box.adjusted(28, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text
        )
        if state is MotionState.PLAYING and duration > 0:
            bar = QRectF(box.left() + 14, box.bottom() - 4, box.width() - 28, 2)
            painter.setBrush(t.color("border"))
            painter.drawRoundedRect(bar, 1, 1)
            bar.setWidth(bar.width() * min(1.0, position / duration))
            painter.setBrush(t.color(token))
            painter.drawRoundedRect(bar, 1, 1)

    def _paint_ink(self, painter: QPainter) -> None:
        if self._ink.elementCount() < 2:
            return
        painter.save()
        painter.setTransform(self._world_transform(), True)
        pen = QPen(self.theme.color("ink", 0.9), 2.2)
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.strokePath(self._ink, pen)
        painter.restore()

    def _paint_robot(self, painter: QPainter) -> None:
        t = self.theme
        pose = self.vm.pose
        o, a, m, b, c = (self._screen(p) for p in pose.joints)
        left, right = t.color("arm_left"), t.color("arm_right")

        # Base rail between the two motors
        rail = QRectF(o.x() - 20, o.y() - 8, (b.x() - o.x()) + 40, 16)
        painter.setPen(QPen(t.color("border"), 1))
        painter.setBrush(t.color("surface_alt"))
        painter.drawRoundedRect(rail, 8, 8)

        # Motor angle arcs (Qt arcs: positive = counter-clockwise, in 1/16 degree)
        for centre, angle, color in ((o, pose.motor_angles[0], left), (b, pose.motor_angles[1], right)):
            painter.setPen(QPen(_with_alpha(color, 0.55), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(
                QRectF(centre.x() - 30, centre.y() - 30, 60, 60), 0, int(math.degrees(angle) * 16)
            )

        # Links: upper (passive) links first, then the driven ones on top
        for start, end, color, width in (
            (a, m, left, 5.0),
            (c, m, right, 5.0),
            (o, a, left, 8.0),
            (b, c, right, 8.0),
        ):
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(start, end)

        # Elbows
        for centre, color in ((a, left), (c, right)):
            painter.setPen(QPen(color, 2.5))
            painter.setBrush(t.color("surface"))
            painter.drawEllipse(centre, 6.5, 6.5)

        # Motors
        for centre, color in ((o, left), (b, right)):
            painter.setPen(QPen(color, 3))
            painter.setBrush(t.color("surface_alt"))
            painter.drawEllipse(centre, 12, 12)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(centre, 3.5, 3.5)

        # Pen tip with a soft glow
        glow = QRadialGradient(m, 26)
        glow.setColorAt(0.0, t.color("accent", 0.45))
        glow.setColorAt(1.0, t.color("accent", 0.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(m, 26, 26)
        painter.setPen(QPen(t.color("surface"), 2.5))
        painter.setBrush(t.color("accent"))
        painter.drawEllipse(m, 7, 7)

        # Motor angle labels under the rail, pointing outwards so they never overlap
        painter.setFont(_font(8, bold=True))
        painter.setPen(left)
        painter.drawText(
            QRectF(o.x() - 110, o.y() + 14, 120, 16),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"φ1 {math.degrees(pose.motor_angles[0]):.1f}°",
        )
        painter.setPen(right)
        painter.drawText(
            QRectF(b.x() - 10, b.y() + 14, 120, 16),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"φ3 {math.degrees(pose.motor_angles[1]):.1f}°",
        )

    def _paint_target(self, painter: QPainter) -> None:
        target = self.vm.target
        if target is None:
            return
        t = self.theme
        pen_tip = self._screen(self.vm.pose.end_point)
        spot = self._screen(target)
        painter.setPen(QPen(t.color("danger", 0.6), 1.5, Qt.PenStyle.DashLine))
        painter.drawLine(pen_tip, spot)
        painter.setPen(QPen(t.color("danger"), 2))
        painter.setBrush(t.color("danger", 0.15))
        painter.drawEllipse(spot, 9, 9)
        d = 4.0
        painter.drawLine(spot + QPointF(-d, -d), spot + QPointF(d, d))
        painter.drawLine(spot + QPointF(-d, d), spot + QPointF(d, -d))

    def _paint_hover(self, painter: QPainter) -> None:
        if self._hover is None or self._drag == "pan":
            return
        t = self.theme
        world = self.view.to_world(self._hover.x(), self._hover.y())
        reachable = self.vm.is_reachable(world)
        text = f"{world[0]:.1f}, {world[1]:.1f} mm"
        if not reachable:
            text += "  ·  out of reach"
        font = _font(8)
        metrics = QFontMetricsF(font)
        box = QRectF(0, 0, metrics.horizontalAdvance(text) + 16, 22)
        box.moveTopLeft(self._hover + QPointF(16, 14))
        if box.right() > self.width() - 8:
            box.moveRight(self._hover.x() - 12)
        if box.bottom() > self.height() - 8:
            box.moveBottom(self._hover.y() - 12)
        painter.setPen(QPen(t.color("danger" if not reachable else "border"), 1))
        painter.setBrush(t.color("surface_alt", 0.95))
        painter.drawRoundedRect(box, 11, 11)
        painter.setFont(font)
        painter.setPen(t.color("danger" if not reachable else "text"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    # ---------------------------------------------------------------- input
    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._last_mouse = event.position()
        button = event.button()
        if button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton) or (
            button == Qt.MouseButton.LeftButton and self._space_held
        ):
            self._drag = "pan"
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif button == Qt.MouseButton.LeftButton:
            self._drag = "pen"
            cursor = self.view.to_world(event.position().x(), event.position().y())
            pen = self.vm.pose.end_point
            if self._near_pen(event.position()):
                # Grabbed the pen itself: keep the grab offset so it doesn't jump
                self._drag_offset = (pen[0] - cursor[0], pen[1] - cursor[1])
            else:
                self._drag_offset = (0.0, 0.0)
                self.smoother.drag_to(cursor)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._hover = None
        self.hoverChanged.emit(None)
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._drag == "pan":
            delta = pos - self._last_mouse
            self.view.pan(delta.x(), delta.y())
            self._view_changed()
        elif self._drag == "pen":
            cursor = self.view.to_world(pos.x(), pos.y())
            self.smoother.drag_to((cursor[0] + self._drag_offset[0], cursor[1] + self._drag_offset[1]))
        else:
            self._hover = pos
            self.hoverChanged.emit(self.view.to_world(pos.x(), pos.y()))
            self.setCursor(
                Qt.CursorShape.OpenHandCursor if self._near_pen(pos) else Qt.CursorShape.CrossCursor
            )
            self.update()
        self._last_mouse = pos

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag == "pen":
            self.smoother.release()  # glide to the last target, then forget an unreachable spot
        self._drag = None
        self._hover = event.position()
        self.setCursor(
            Qt.CursorShape.OpenHandCursor if self._near_pen(event.position()) else Qt.CursorShape.CrossCursor
        )
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        factor = ZOOM_PER_WHEEL_STEP ** event.angleDelta().y()
        self.view.zoom_at(event.position().x(), event.position().y(), factor)
        self._view_changed()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self.fit_view()
        else:
            super().mouseDoubleClickEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = None
        self.hoverChanged.emit(None)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        modifiers = event.modifiers()
        step = NUDGE_MM["normal"]
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            step = NUDGE_MM["coarse"]
        elif modifiers & Qt.KeyboardModifier.AltModifier:
            step = NUDGE_MM["fine"]
        moves = {
            Qt.Key.Key_Left: (-step, 0.0),
            Qt.Key.Key_Right: (step, 0.0),
            Qt.Key.Key_Up: (0.0, step),
            Qt.Key.Key_Down: (0.0, -step),
        }
        if key in moves:
            self.smoother.cancel()
            self.vm.nudge(*moves[key])
            self.vm.clear_target()
        elif key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom(1.25)
        elif key == Qt.Key.Key_Minus:
            self.zoom(0.8)
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            super().keyReleaseEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        self.view.width, self.view.height = self.width(), self.height()
        if not self._fitted:
            self.fit_view(animate=False)
            self._fitted = True
        self._view_changed()
        super().resizeEvent(event)

    def _near_pen(self, pos: QPointF) -> bool:
        pen = self._screen(self.vm.pose.end_point)
        return math.hypot(pos.x() - pen.x(), pos.y() - pen.y()) <= PEN_GRAB_RADIUS_PX

    # ------------------------------------------------------------ animation
    def _animate_view_to(self, scale: float, cx: float, cy: float) -> None:
        start = (self.view.scale, self.view.center_x, self.view.center_y)
        if self._view_animation is not None:
            self._view_animation.stop()
        animation = QVariantAnimation(self)
        animation.setDuration(280)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        def step(progress: float) -> None:
            # Interpolate the zoom geometrically so it feels uniform
            self.view.scale = start[0] * (scale / start[0]) ** progress
            self.view.center_x = start[1] + (cx - start[1]) * progress
            self.view.center_y = start[2] + (cy - start[2]) * progress
            self._view_changed()

        animation.valueChanged.connect(step)
        animation.start()
        self._view_animation = animation


def _font(point_size: float, bold: bool = False) -> QFont:
    font = QFont()
    font.setPointSizeF(point_size)
    font.setBold(bold)
    return font


def _with_alpha(color: QColor, alpha: float) -> QColor:
    result = QColor(color)
    result.setAlphaF(alpha)
    return result


def _clock_text(seconds: float) -> str:
    minutes, rest = divmod(max(0.0, seconds), 60)
    return f"{int(minutes)}:{rest:04.1f}"
