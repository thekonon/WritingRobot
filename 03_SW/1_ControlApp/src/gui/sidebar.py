"""Sidebar: connection, pen position, motor dials, drawing options and motion (smoothing, record/replay).

The sidebar talks to the ViewModel for robot state, and *emits signals* for
pure view options (fit, layers, theme). MainWindow routes those to the canvas,
so the sidebar never needs a reference to the canvas.
"""

import math

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..mechanics.robot import Point
from .recording import SPEEDS, MotionRecorder, MotionState
from .smoothing import PenSmoother
from .theme import Theme
from .motor_link import RobotInfo
from .view_model import ACCELERATION_LIMIT, MAX_VELOCITY_LIMIT, LinkState, Pose, RobotViewModel
from .widgets.angle_dial import AngleDial
from .widgets.basic import Card, StatusDot, ToggleSwitch

SIDEBAR_WIDTH: int = 330
NO_REPLY_WARNING_S: float = 2.0  # robot line turns red after this long without an answer


def _robot_info_text(info: RobotInfo) -> str:
    """Two lines for the Connection card: does the robot answer, and what did it say."""
    traffic = f"sent {info.frames_sent} · received {info.frames_received}"
    if info.seconds_since_reply is None:
        return (
            f"No answer from the robot yet ({traffic}).\n"
            "Firmware flashed? UART: TX↔RX crossed, GND, port and baud rate."
        )
    lines = []
    if info.seconds_since_reply > NO_REPLY_WARNING_S:
        lines.append(f"Robot silent for {info.seconds_since_reply:.0f} s ({traffic})")
    else:
        lines.append(f"Robot answers · {traffic}")
    details = []
    if info.firmware is not None:
        details.append(f"firmware {info.firmware[0]}.{info.firmware[1]}")
    if info.microstepping is not None:
        details.append(f"1/{2 ** info.microstepping[0]} step")
    if info.steps is not None:
        details.append(f"steps L {info.steps[0]} R {info.steps[1]}")
    if details:
        lines.append(" · ".join(details))
    if info.motion is not None:
        limits = f"limits {info.motion[0]} steps/s · {info.motion[1]} steps/s²"
        lines.append(limits + (" · new ones when stopped" if info.motion_pending else ""))
    if info.queue_size is not None:
        queue = f"queue {info.queue_size - (info.queue_free or 0)}/{info.queue_size}"
        if info.pending:
            queue += f" · {info.pending} waiting in the app"
        lines.append(queue + (" · moving" if info.moving else ""))
    return "\n".join(lines)


class Sidebar(QScrollArea):
    fitRequested = Signal()
    layerToggled = Signal(str, bool)  # "workspace" | "singularity" | "ghost", visible
    themeToggleRequested = Signal()
    recordToggleRequested = Signal()
    playToggleRequested = Signal()
    openRequested = Signal()
    saveRequested = Signal()

    def __init__(
        self,
        view_model: RobotViewModel,
        recorder: MotionRecorder,
        smoother: PenSmoother,
        theme: Theme,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.vm = view_model
        self.recorder = recorder
        self.smoother = smoother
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
        layout.addWidget(self._build_speed_card())
        layout.addWidget(self._build_motion_card())
        layout.addWidget(self._build_drawing_card())
        layout.addStretch(1)
        layout.addWidget(self._build_footer())

        view_model.poseChanged.connect(self._on_pose_changed)
        view_model.linkStateChanged.connect(self._on_link_state)
        view_model.inkChanged.connect(self.ink_switch.setChecked)
        recorder.stateChanged.connect(self._on_motion_state)
        recorder.progressChanged.connect(self._on_motion_progress)
        recorder.takeChanged.connect(lambda: self._on_motion_state(recorder.state))
        smoother.smoothingChanged.connect(self._on_smoothing_changed)
        self._on_pose_changed(view_model.pose)
        self._on_link_state(view_model.link_state, "")
        self._on_motion_state(recorder.state)
        self._on_smoothing_changed(smoother.smoothing)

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

        # Link picker (CAN / UART / RTT); hidden when there is only one link
        self.link_combo = QComboBox()
        self.link_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link_combo.addItems(self.vm.link_names)
        self.link_combo.setCurrentText(self.vm.link_name)
        self.link_combo.setToolTip("How the app talks to the robot. Switch while disconnected.")
        self.link_combo.setVisible(len(self.vm.link_names) > 1)
        self.link_combo.currentTextChanged.connect(self._on_link_selected)
        self.vm.linkChanged.connect(self._on_link_changed)
        card.body.addWidget(self.link_combo)

        self.link_label = QLabel(self.vm.link.description)
        self.link_label.setObjectName("Mono")
        self.link_label.setWordWrap(True)
        card.body.addWidget(self.link_label)
        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        card.body.addWidget(self.error_label)

        # What the robot answers (UART/RTT): proof that the link works both ways
        self.robot_label = QLabel()
        self.robot_label.setObjectName("Mono")
        self.robot_label.setWordWrap(True)
        self.robot_label.hide()
        card.body.addWidget(self.robot_label)
        self.vm.robotInfoChanged.connect(self._on_robot_info)
        return card

    def _on_robot_info(self, info: RobotInfo | None) -> None:
        self.robot_label.setVisible(info is not None)
        if info is None:
            return
        silent = info.seconds_since_reply is None or info.seconds_since_reply > NO_REPLY_WARNING_S
        self.robot_label.setObjectName("ErrorText" if silent else "Mono")
        self.robot_label.style().unpolish(self.robot_label)
        self.robot_label.style().polish(self.robot_label)
        self.robot_label.setText(_robot_info_text(info))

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

    def _build_speed_card(self) -> Card:
        """The robot's speed limits (per motor, in microsteps), sent to the firmware at runtime."""
        card = Card("Robot speed")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        self.max_velocity_input = _int_spin_box(1, MAX_VELOCITY_LIMIT, 100, " steps/s")
        self.acceleration_input = _int_spin_box(1, ACCELERATION_LIMIT, 1000, " steps/s²")
        for column, (name, box) in enumerate(
            (("Max speed", self.max_velocity_input), ("Acceleration", self.acceleration_input))
        ):
            label = QLabel(name)
            label.setObjectName("Muted")
            grid.addWidget(label, 0, column)
            grid.addWidget(box, 1, column)
            box.editingFinished.connect(self._on_speed_edited)
        self.max_velocity_input.setToolTip("Top speed of each motor, in microsteps per second")
        self.acceleration_input.setToolTip(
            "Acceleration and braking of each motor. A lower value waits until the motors stop."
        )
        card.body.addLayout(grid)
        self.speed_hint = QLabel()
        self.speed_hint.setObjectName("Muted")
        self.speed_hint.setStyleSheet("font-size: 8pt;")
        self.speed_hint.setWordWrap(True)
        card.body.addWidget(self.speed_hint)
        self.vm.motionLimitsChanged.connect(self._on_motion_limits)
        self._on_motion_limits(*self.vm.motion_limits)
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
        self.ghost_switch = ToggleSwitch(self.theme, True)
        self.ghost_switch.toggled.connect(lambda on: self.layerToggled.emit("ghost", on))
        card.body.addLayout(_switch_row("Recorded path", "Preview of the current take", self.ghost_switch))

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

    def _build_motion_card(self) -> Card:
        card = Card("Motion")

        # Smoothing
        header = QHBoxLayout()
        header.addWidget(QLabel("Drag smoothing"))
        self.smoothing_value = QLabel()
        self.smoothing_value.setObjectName("Muted")
        header.addWidget(self.smoothing_value, 0, Qt.AlignmentFlag.AlignRight)
        card.body.addLayout(header)
        self.smoothing_slider = QSlider(Qt.Orientation.Horizontal)
        self.smoothing_slider.setRange(0, 100)
        self.smoothing_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.smoothing_slider.setToolTip(
            "The pen follows the mouse with a soft lag that filters out hand jitter. 0 = off."
        )
        self.smoothing_slider.valueChanged.connect(lambda v: self.smoother.set_smoothing(v / 100))
        card.body.addWidget(self.smoothing_slider)

        # Record / play
        transport = QHBoxLayout()
        self.record_button = QPushButton()
        self.record_button.setToolTip("Record every pen movement  ·  R")
        self.record_button.clicked.connect(self.recordToggleRequested)
        self.play_button = QPushButton()
        self.play_button.setToolTip("Replay the take (it drives the robot too)  ·  P")
        self.play_button.clicked.connect(self.playToggleRequested)
        for button in (self.record_button, self.play_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            transport.addWidget(button)
        card.body.addLayout(transport)

        # Speed + loop
        options = QHBoxLayout()
        options.setSpacing(4)
        self.speed_group = QButtonGroup(self)
        for speed in SPEEDS:
            button = QPushButton(f"{speed:g}×")
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setChecked(speed == self.recorder.speed)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip("Replay speed")
            button.clicked.connect(lambda _=False, v=speed: self.recorder.set_speed(v))
            self.speed_group.addButton(button)
            options.addWidget(button)
        options.addSpacing(10)
        loop_label = QLabel("Loop")
        loop_label.setObjectName("Muted")
        options.addWidget(loop_label)
        self.loop_switch = ToggleSwitch(self.theme, self.recorder.loop)
        self.loop_switch.toggled.connect(self.recorder.set_loop)
        options.addWidget(self.loop_switch)
        card.body.addLayout(options)

        self.motion_info = QLabel()
        self.motion_info.setObjectName("Mono")
        card.body.addWidget(self.motion_info)

        files = QHBoxLayout()
        self.open_button = QPushButton("Open…")
        self.open_button.setToolTip("Load a recording  ·  Ctrl+O")
        self.open_button.clicked.connect(self.openRequested)
        self.save_button = QPushButton("Save…")
        self.save_button.setToolTip("Save the recording  ·  Ctrl+S")
        self.save_button.clicked.connect(self.saveRequested)
        self.clear_take_button = QPushButton("Clear")
        self.clear_take_button.setObjectName("Danger")
        self.clear_take_button.clicked.connect(self.recorder.clear)
        for button in (self.open_button, self.save_button, self.clear_take_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            files.addWidget(button)
        card.body.addLayout(files)
        return card

    def _build_footer(self) -> QLabel:
        lengths = " · ".join(f"{v:g}" for v in self.vm.robot.lengths)
        footer = QLabel(f"l1–l5  {lengths} mm")
        footer.setObjectName("Mono")
        footer.setWordWrap(True)
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setToolTip("Arm lengths from 0_Settings/settings.yaml")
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
            self.ghost_switch,
            self.loop_switch,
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
        self.link_combo.setEnabled(not connected)

    def _on_link_selected(self, name: str) -> None:
        if not self.vm.select_link(name):
            self.link_combo.setCurrentText(self.vm.link_name)  # refused: show the real one

    def _on_link_changed(self, name: str) -> None:
        self.link_combo.setCurrentText(name)
        self.link_label.setText(self.vm.link.description)

    def _on_smoothing_changed(self, amount: float) -> None:
        value = round(amount * 100)
        if self.smoothing_slider.value() != value:
            self.smoothing_slider.blockSignals(True)
            self.smoothing_slider.setValue(value)
            self.smoothing_slider.blockSignals(False)
        self.smoothing_value.setText("Off" if value == 0 else f"{value} %")

    def _on_motion_state(self, state: MotionState) -> None:
        recorder = self.recorder
        recording, playing = state is MotionState.RECORDING, state is MotionState.PLAYING
        self.record_button.setText("■  Stop" if recording else "●  Record")
        self.record_button.setObjectName("Danger" if recording else "")
        self.play_button.setText("■  Stop" if playing else "▶  Play")
        self.play_button.setObjectName("Primary" if recorder.has_take and not playing else "")
        for button in (self.record_button, self.play_button):
            button.style().unpolish(button)
            button.style().polish(button)
        self.record_button.setEnabled(not playing)
        self.play_button.setEnabled(recorder.has_take and not recording)
        self.save_button.setEnabled(recorder.has_take and state is MotionState.IDLE)
        self.clear_take_button.setEnabled(recorder.has_take and state is MotionState.IDLE)
        self.open_button.setEnabled(state is MotionState.IDLE)
        self._on_motion_progress(0.0 if not recording else recorder.duration, recorder.duration)

    def _on_motion_progress(self, position: float, duration: float) -> None:
        state = self.recorder.state
        if state is MotionState.RECORDING:
            text = f"● recording  {position:6.1f} s"
        elif state is MotionState.PLAYING:
            text = f"▶ {position:6.1f} / {duration:.1f} s"
        elif self.recorder.has_take:
            text = f"{duration:.1f} s · {len(self.recorder.samples)} samples"
        else:
            text = "No recording yet"
        self.motion_info.setText(text)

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

    def _on_speed_edited(self) -> None:
        self.vm.set_motion_limits(self.max_velocity_input.value(), self.acceleration_input.value())

    def _on_motion_limits(self, max_velocity: int, acceleration: int) -> None:
        for box, value in ((self.max_velocity_input, max_velocity), (self.acceleration_input, acceleration)):
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)
        degrees = 360.0 / self.vm.steps_per_arm_turn
        self.speed_hint.setText(
            f"Arm: {max_velocity * degrees:.0f} °/s, {acceleration * degrees:.0f} °/s² · "
            f"full speed after {max_velocity / acceleration * 1000:.0f} ms"
        )


def _int_spin_box(minimum: int, maximum: int, step: int, suffix: str) -> QSpinBox:
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setSingleStep(step)
    box.setSuffix(suffix)
    box.setKeyboardTracking(False)  # act on Enter / focus out, not on every key
    box.setAlignment(Qt.AlignmentFlag.AlignRight)
    return box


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
