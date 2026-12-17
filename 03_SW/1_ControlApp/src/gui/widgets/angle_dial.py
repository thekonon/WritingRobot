"""AngleDial: a custom-painted motor dial.

0° points right (+X) and angles grow counter-clockwise, the same convention
as the robot itself, so the dial looks like the motor seen from above.
"""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QWheelEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import Theme

FINE_STEP_DEG: float = 0.5
COARSE_STEP_DEG: float = 5.0


class AngleDial(QWidget):
    angleEdited = Signal(float)  # radians, only emitted for user input

    def __init__(self, title: str, color_token: str, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title = title
        self.color_token = color_token
        self.theme = theme
        self._angle: float = 0.0
        self._dragging = False
        self._hovered = False
        self._error_level: float = 0.0  # 0..1, animated red flash

        self._flash = QVariantAnimation(self)
        self._flash.setDuration(600)
        self._flash.setStartValue(1.0)
        self._flash.setEndValue(0.0)
        self._flash.valueChanged.connect(self._on_flash)

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumSize(118, 128)
        self.setToolTip("Drag to turn · wheel or arrow keys: 0.5° · with Shift: 5°")

    def sizeHint(self) -> QSize:
        return QSize(140, 150)

    # ------------------------------------------------------------ public API
    def angle(self) -> float:
        return self._angle

    def setAngle(self, radians: float) -> None:
        """Programmatic update (does not emit angleEdited)."""
        radians %= math.tau
        if radians != self._angle:
            self._angle = radians
            self.update()

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.update()

    def flash_error(self) -> None:
        """Briefly turn red: the requested angle was rejected."""
        self._flash.stop()
        self._flash.start()

    # -------------------------------------------------------------- geometry
    def _ring(self) -> tuple[QPointF, float]:
        size = min(self.width(), self.height() - 18)
        radius = size / 2 - 12
        return QPointF(self.width() / 2, 6 + size / 2), radius

    # --------------------------------------------------------------- painting
    def paintEvent(self, event: QPaintEvent) -> None:
        t = self.theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre, radius = self._ring()
        ring_rect = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
        color = _mix(t.color(self.color_token), t.color("danger"), self._error_level)

        # Ticks every 30°, longer at the quarters
        for i in range(12):
            a = math.radians(i * 30)
            inner = radius - (13 if i % 3 == 0 else 9)
            outer = radius - 5
            painter.setPen(QPen(t.color("text_muted", 0.6 if i % 3 == 0 else 0.3), 1.2))
            painter.drawLine(
                QPointF(centre.x() + inner * math.cos(a), centre.y() - inner * math.sin(a)),
                QPointF(centre.x() + outer * math.cos(a), centre.y() - outer * math.sin(a)),
            )

        # Track and value arc
        painter.setPen(QPen(t.color("surface_alt"), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawEllipse(ring_rect)
        if self.hasFocus():
            painter.setPen(QPen(t.color("accent", 0.35), 1))
            painter.drawEllipse(ring_rect.adjusted(-6, -6, 6, 6))
        painter.setPen(QPen(color, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(ring_rect, 0, int(math.degrees(self._angle) * 16))

        # Handle
        handle = QPointF(
            centre.x() + radius * math.cos(self._angle), centre.y() - radius * math.sin(self._angle)
        )
        size = 9.5 if (self._dragging or self._hovered) else 8.0
        painter.setPen(QPen(t.color("surface"), 3))
        painter.setBrush(color)
        painter.drawEllipse(handle, size, size)

        # Value in the middle
        value_font = QFont()
        value_font.setPointSizeF(max(10.0, radius / 3.6))
        value_font.setBold(True)
        painter.setFont(value_font)
        painter.setPen(t.color("text"))
        painter.drawText(
            QRectF(centre.x() - radius, centre.y() - radius / 2, 2 * radius, radius),
            Qt.AlignmentFlag.AlignCenter,
            f"{math.degrees(self._angle):.1f}°",
        )

        # Title below the ring
        title_font = QFont()
        title_font.setPointSizeF(8)
        painter.setFont(title_font)
        painter.setPen(t.color("text_muted"))
        painter.drawText(
            QRectF(0, self.height() - 18, self.width(), 16), Qt.AlignmentFlag.AlignCenter, self.title
        )

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._edit(self._angle_at(event.position()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            self._edit(self._angle_at(event.position()))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._dragging = False
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        self._step(steps, event.modifiers())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self._step(1, event.modifiers())
        elif event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self._step(-1, event.modifiers())
        else:
            super().keyPressEvent(event)

    def _step(self, steps: float, modifiers: Qt.KeyboardModifier) -> None:
        size = COARSE_STEP_DEG if modifiers & Qt.KeyboardModifier.ShiftModifier else FINE_STEP_DEG
        self._edit(self._angle + math.radians(steps * size))

    def _angle_at(self, pos: QPointF) -> float:
        centre, _ = self._ring()
        return math.atan2(-(pos.y() - centre.y()), pos.x() - centre.x()) % math.tau

    def _edit(self, radians: float) -> None:
        self.angleEdited.emit(radians % math.tau)

    def _on_flash(self, value: float) -> None:
        self._error_level = value
        self.update()


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * t,
        a.greenF() + (b.greenF() - a.greenF()) * t,
        a.blueF() + (b.blueF() - a.blueF()) * t,
        1.0,
    )
