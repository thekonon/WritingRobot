"""Sidebar: connection, pen position, motor dials and drawing options.

The sidebar talks to the ViewModel for robot state, and *emits signals* for
pure view options (fit, layers, theme). MainWindow routes those to the canvas,
so the sidebar never needs a reference to the canvas.
"""

import math

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..mechanics.robot import Point
from .theme import Theme
from .view_model import LinkState, Pose, RobotViewModel
from .widgets.angle_dial import AngleDial
from .widgets.basic import Card, StatusDot, ToggleSwitch

SIDEBAR_WIDTH: int = 330


class Sidebar(QScrollArea):
    fitRequested = Signal()
    layerToggled = Signal(str, bool)  # "workspace" | "singularity", visible
    themeToggleRequested = Signal()

    def __init__(self, view_model: RobotViewModel, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.vm = view_model
        self.theme = theme
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedWidth(SIDEBAR_WIDTH)

        content = QWidget()
        self.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(10)
        layout.addLayout(self._build_header())
        layout.addWidget(self._build_connection_card())
        layout.addWidget(self._build_pen_card())
        layout.addWidget(self._build_motor_card())
        layout.addWidget(self._build_drawing_card())
        layout.addStretch(1)
        layout.addWidget(self._build_footer())

        view_model.poseChanged.connect(self._on_pose_changed)
        view_model.linkStateChanged.connect(self._on_link_state)
        view_model.inkChanged.connect(self.ink_switch.setChecked)
        self._on_pose_changed(view_model.pose)
        self._on_link_state(view_model.link_state, "")

    # ------------------------------------------------------------- building
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(4, 4, 0, 4)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        title = QLabel("Writing Robot")
        title.setObjectName("AppTitle")
        subtitle = QLabel("Five-bar plotter control")
        subtitle.setObjectName("AppSubtitle")
        texts.addWidget(title)
        texts.addWidget(subtitle)
        row.addLayout(texts, 1)
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("Icon")
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.clicked.connect(self.themeToggleRequested)
        row.addWidget(self.theme_button, 0, Qt.AlignmentFlag.AlignTop)
        self._update_theme_button()
        return row

    def _build_connection_card(self) -> Card:
        card = Card("Connection")
        status = QHBoxLayout()
        status.setSpacing(8)
        self.status_dot = StatusDot(self.theme)
        self.status_label = QLabel()
        self.status_label.setStyleSheet("font-weight: 600;")
        status.addWidget(self.status_dot)
        status.addWidget(self.status_label, 1)
        self.connect_button = QPushButton()
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.clicked.connect(self._on_connect_clicked)
        status.addWidget(self.connect_button)
        card.body.addLayout(status)

        self.link_label = QLabel(self.vm.link.description)
        self.link_label.setObjectName("Mono")
        self.link_label.setWordWrap(True)
        card.body.addWidget(self.link_label)
        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        card.body.addWidget(self.error_label)
        return card

    def _build_pen_card(self) -> Card:
        card = Card("Pen position")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.x_input = _spin_box(-2000, 2000, " mm")
        self.y_input = _spin_box(-2000, 2000, " mm")
        for column, (name, box) in enumerate((("X", self.x_input), ("Y", self.y_input))):
            label = QLabel(name)
            label.setObjectName("Muted")
            grid.addWidget(label, 0, column)
            grid.addWidget(box, 1, column)
            box.editingFinished.connect(self._on_pen_edited)
            box.setToolTip("Type a position and press Enter, or drag the pen on the canvas")
        card.body.addLayout(grid)
        return card

    def _build_motor_card(self) -> Card:
        card = Card("Motors")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.dial_1 = AngleDial("Motor 1 · φ1", "arm_left", self.theme)
        self.dial_2 = AngleDial("Motor 2 · φ3", "arm_right", self.theme)
        self.angle_1_input = _spin_box(0, 360, "°", wrapping=True)
        self.angle_2_input = _spin_box(0, 360, "°", wrapping=True)
        for column, (dial, box) in enumerate(
            ((self.dial_1, self.angle_1_input), (self.dial_2, self.angle_2_input))
        ):
            grid.addWidget(dial, 0, column)
            grid.addWidget(box, 1, column)
        self.dial_1.angleEdited.connect(lambda a: self._on_motor_edited(a, None, self.dial_1))
        self.dial_2.angleEdited.connect(lambda a: self._on_motor_edited(None, a, self.dial_2))
        self.angle_1_input.editingFinished.connect(
            lambda: self._on_motor_edited(math.radians(self.angle_1_input.value()), None, self.dial_1)
        )
        self.angle_2_input.editingFinished.connect(
            lambda: self._on_motor_edited(None, math.radians(self.angle_2_input.value()), self.dial_2)
        )
        card.body.addLayout(grid)
        return card

    def _build_drawing_card(self) -> Card:
        card = Card("Drawing")
        self.ink_switch = ToggleSwitch(self.theme, self.vm.ink)
        self.ink_switch.toggled.connect(self.vm.set_ink)
        card.body.addLayout(_switch_row("Ink trail", "Draw while the pen moves  ·  I", self.ink_switch))
        self.workspace_switch = ToggleSwitch(self.theme, True)
        self.workspace_switch.toggled.connect(lambda on: self.layerToggled.emit("workspace", on))
        card.body.addLayout(_switch_row("Reachable area", "Where the pen can go", self.workspace_switch))
        self.singularity_switch = ToggleSwitch(self.theme, True)
        self.singularity_switch.toggled.connect(lambda on: self.layerToggled.emit("singularity", on))
        card.body.addLayout(_switch_row("Singularity", "Upper links aligned", self.singularity_switch))

        buttons = QHBoxLayout()
        clear = QPushButton("Clear ink")
        clear.setObjectName("Danger")
        clear.clicked.connect(self.vm.clear_trail)
        fit = QPushButton("Fit view")
        fit.clicked.connect(self.fitRequested)
        for button in (clear, fit):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        card.body.addLayout(buttons)
        return card

    def _build_footer(self) -> QLabel:
        lengths = " · ".join(f"{v:g}" for v in self.vm.robot.lengths)
        footer = QLabel(f"l1–l5  {lengths} mm")
        footer.setObjectName("Mono")
        footer.setWordWrap(True)
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setToolTip("Arm lengths from config.yaml")
        return footer

    # --------------------------------------------------------------- theming
    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        for widget in (
            self.dial_1,
            self.dial_2,
            self.status_dot,
            self.ink_switch,
            self.workspace_switch,
            self.singularity_switch,
        ):
            widget.set_theme(theme)
        self._update_theme_button()

    def _update_theme_button(self) -> None:
        dark = self.theme.name == "dark"
        self.theme_button.setText("☀" if dark else "☾")
        self.theme_button.setToolTip(f"Switch to {'light' if dark else 'dark'} theme  ·  Ctrl+T")

    # ------------------------------------------------------------ vm → view
    def _on_pose_changed(self, pose: Pose) -> None:
        for box, value in ((self.x_input, pose.end_point[0]), (self.y_input, pose.end_point[1])):
            if not box.hasFocus():
                _set_quietly(box, value)
        _set_quietly(self.angle_1_input, math.degrees(pose.motor_angles[0]))
        _set_quietly(self.angle_2_input, math.degrees(pose.motor_angles[1]))
        self.dial_1.setAngle(pose.motor_angles[0])
        self.dial_2.setAngle(pose.motor_angles[1])

    def _on_link_state(self, state: LinkState, message: str) -> None:
        tokens = {
            LinkState.DISCONNECTED: "text_muted",
            LinkState.CONNECTED: "success",
            LinkState.ERROR: "danger",
        }
        self.status_dot.set_state(tokens[state])
        self.status_label.setText(state.value)
        connected = state is LinkState.CONNECTED
        self.connect_button.setText("Disconnect" if connected else "Connect")
        self.connect_button.setObjectName("" if connected else "Primary")
        self.connect_button.style().unpolish(self.connect_button)
        self.connect_button.style().polish(self.connect_button)
        self.error_label.setVisible(state is LinkState.ERROR and bool(message))
        self.error_label.setText(message)

    # ------------------------------------------------------------ view → vm
    def _on_connect_clicked(self) -> None:
        if self.vm.link_state is LinkState.CONNECTED:
            self.vm.disconnect_link()
        else:
            self.vm.connect_link()

    def _on_pen_edited(self) -> None:
        target: Point = (self.x_input.value(), self.y_input.value())
        if target == self.vm.pose.end_point:
            return
        if not self.vm.move_pen_to(target, clamp=False):
            self.vm.clear_target()
            for box in (self.x_input, self.y_input):
                _flash_invalid(box)
            self._on_pose_changed(self.vm.pose)

    def _on_motor_edited(self, angle_1: float | None, angle_2: float | None, dial: AngleDial) -> None:
        if not self.vm.set_motor_angles(angle_1, angle_2):
            dial.flash_error()
            self._on_pose_changed(self.vm.pose)  # snap inputs back to the real pose


def _spin_box(minimum: float, maximum: float, suffix: str, wrapping: bool = False) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(minimum, maximum)
    box.setDecimals(1)
    box.setSuffix(suffix)
    box.setWrapping(wrapping)
    box.setKeyboardTracking(False)  # act on Enter / focus out, not on every key
    box.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
    box.setAlignment(Qt.AlignmentFlag.AlignRight)
    return box


def _switch_row(title: str, hint: str, switch: ToggleSwitch) -> QHBoxLayout:
    row = QHBoxLayout()
    texts = QVBoxLayout()
    texts.setSpacing(0)
    texts.addWidget(QLabel(title))
    hint_label = QLabel(hint)
    hint_label.setObjectName("Muted")
    hint_label.setStyleSheet("font-size: 8pt;")
    hint_label.setWordWrap(True)
    texts.addWidget(hint_label)
    row.addLayout(texts, 1)
    row.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _set_quietly(box: QDoubleSpinBox, value: float) -> None:
    """Update a spin box without triggering its editing signals."""
    box.blockSignals(True)
    box.setValue(value)
    box.blockSignals(False)


def _flash_invalid(box: QDoubleSpinBox) -> None:
    """Red border for a moment (the stylesheet styles [invalid="true"])."""

    def restyle(invalid: bool) -> None:
        box.setProperty("invalid", invalid)
        box.style().unpolish(box)
        box.style().polish(box)

    restyle(True)
    QTimer.singleShot(900, lambda: restyle(False))
