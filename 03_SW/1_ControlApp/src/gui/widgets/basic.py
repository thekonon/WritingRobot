"""Small reusable widgets: Card, ToggleSwitch, StatusDot."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent
from PySide6.QtWidgets import QAbstractButton, QFrame, QLabel, QVBoxLayout, QWidget

from ..theme import Theme


class Card(QFrame):
    """Rounded panel with a small caps title; put content into card.body."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 14)
        layout.setSpacing(8)
        label = QLabel(title.upper())
        label.setObjectName("CardTitle")
        font = label.font()
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        label.setFont(font)
        layout.addWidget(label)
        self.body = layout


class ToggleSwitch(QAbstractButton):
    """iOS-style on/off switch with an animated knob."""

    def __init__(self, theme: Theme, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._position = 1.0 if checked else 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(160)
        self._animation.valueChanged.connect(self._on_animate)
        self.toggled.connect(self._start_animation)

    def sizeHint(self) -> QSize:
        return QSize(40, 22)

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.update()

    def _start_animation(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._position)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def _on_animate(self, value: float) -> None:
        self._position = value
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        t = self.theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, 1, self.width() - 2, self.height() - 2)
        off, on = t.color("border"), t.color("accent")
        p = self._position
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            QColor.fromRgbF(
                off.redF() + (on.redF() - off.redF()) * p,
                off.greenF() + (on.greenF() - off.greenF()) * p,
                off.blueF() + (on.blueF() - off.blueF()) * p,
            )
        )
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        radius = track.height() / 2 - 3
        x = track.left() + 3 + radius + p * (track.width() - 6 - 2 * radius)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QPointF(x, track.center().y()), radius, radius)


class StatusDot(QWidget):
    """Small coloured dot with a soft halo, e.g. for the connection state."""

    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.token = "text_muted"
        self.setFixedSize(14, 14)

    def set_state(self, token: str) -> None:
        self.token = token
        self.update()

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        centre = QPointF(self.width() / 2, self.height() / 2)
        painter.setBrush(self.theme.color(self.token, 0.25))
        painter.drawEllipse(centre, 7, 7)
        painter.setBrush(self.theme.color(self.token))
        painter.drawEllipse(centre, 4, 4)
