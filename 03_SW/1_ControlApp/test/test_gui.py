"""Smoke tests of the real widgets, headless (QT_QPA_PLATFORM=offscreen, see conftest.py)."""

import json
import math
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QEnterEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.config import Config, ConnectionConfig, SerialConfig
from src.gui import app as app_module
from src.gui import main_window
from src.gui.app import create_main_window
from src.gui.view_model import LinkState

from .test_view_model import FakeLink


@pytest.fixture
def window(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = create_main_window(Config(), settings, FakeLink())
    window.resize(1200, 800)
    window.smoother.set_smoothing(0)  # direct dragging unless a test turns smoothing on
    window.show()
    QTest.qWaitForWindowExposed(window)
    yield window
    window.close()


def test_link_picker(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    config = Config(connection=ConnectionConfig(link="rtt"), serial=SerialConfig(port="loop://"))
    window = create_main_window(config, settings)  # the real links, as in the app
    sidebar = window.sidebar
    try:
        assert not sidebar.link_combo.isHidden()
        assert [sidebar.link_combo.itemText(i) for i in range(3)] == ["CAN", "UART", "RTT (ST-Link)"]
        assert sidebar.link_combo.currentText() == "RTT (ST-Link)"
        assert "RTT" in sidebar.link_label.text()

        sidebar.link_combo.setCurrentText("UART")
        assert window.vm.link_name == "UART"
        assert sidebar.link_label.text() == "UART · loop:// · 115200 Bd"

        sidebar.connect_button.click()  # loop:// opens without hardware
        assert window.vm.link_state is LinkState.CONNECTED
        assert not sidebar.link_combo.isEnabled()
        sidebar._on_link_selected("CAN")  # e.g. a programmatic change while connected
        assert window.vm.link_name == "UART"
        assert sidebar.link_combo.currentText() == "UART"
        sidebar.connect_button.click()
        assert sidebar.link_combo.isEnabled()
    finally:
        window.close()


def test_single_link_hides_the_picker(window):
    assert window.sidebar.link_combo.isHidden()


def wait_until(condition, timeout_ms: int = 3000) -> None:
    """Run the event loop until condition() is true (PySide6 has no QTest.qWaitFor)."""
    for _ in range(timeout_ms // 10):
        if condition():
            return
        QTest.qWait(10)
    raise AssertionError("condition not met in time")


def screen_point(window, x, y) -> QPoint:
    sx, sy = window.canvas.view.to_screen(x, y)
    return QPoint(round(sx), round(sy))


def test_drag_moves_pen(window):
    canvas = window.canvas
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, 40, 130))
    assert window.vm.pose.end_point == pytest.approx((40, 130), abs=1)
    QTest.mouseMove(canvas, screen_point(window, 0, 160))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, 0, 160))
    assert window.vm.pose.end_point == pytest.approx((0, 160), abs=1)
    assert window.sidebar.x_input.value() == pytest.approx(window.vm.pose.end_point[0], abs=0.05)


def test_grabbing_the_pen_does_not_jump(window):
    canvas = window.canvas
    window.vm.move_pen_to((30, 140))
    grab = screen_point(window, 30, 140) + QPoint(5, 0)  # slightly off the tip
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=grab)
    assert window.vm.pose.end_point == (30, 140)


def test_right_drag_pans_without_moving_pen(window):
    canvas = window.canvas
    pose = window.vm.pose
    centre = (canvas.view.center_x, canvas.view.center_y)
    QTest.mousePress(canvas, Qt.MouseButton.RightButton, pos=QPoint(300, 300))
    QTest.mouseMove(canvas, QPoint(360, 300))
    QTest.mouseRelease(canvas, Qt.MouseButton.RightButton, pos=QPoint(360, 300))
    assert canvas.view.center_x < centre[0]
    assert window.vm.pose == pose


def test_keyboard_nudge(window):
    window.vm.move_pen_to((30, 140))
    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_Right)
    QTest.keyClick(window.canvas, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    assert window.vm.pose.end_point == pytest.approx((31, 150))


def test_dial_turns_motor(window):
    window.vm.move_pen_to((30, 140))
    angle_1 = window.vm.pose.motor_angles[0]
    dial = window.sidebar.dial_1
    dial.setFocus()
    QTest.keyClick(dial, Qt.Key.Key_Right)  # +0.5°
    assert window.vm.pose.motor_angles[0] == pytest.approx(angle_1 + math.radians(0.5))
    assert dial.angle() == pytest.approx(window.vm.pose.motor_angles[0])


def test_pen_inputs(window):
    sidebar = window.sidebar
    sidebar.x_input.setValue(12.5)
    sidebar.y_input.setValue(150)
    sidebar._on_pen_edited()
    assert window.vm.pose.end_point == (12.5, 150)
    sidebar.y_input.setValue(1000)  # unreachable: rejected, inputs snap back
    sidebar._on_pen_edited()
    assert window.vm.pose.end_point == (12.5, 150)
    assert sidebar.y_input.value() == 150


def test_connect_button(window):
    window.sidebar.connect_button.click()
    assert window.vm.link_state is LinkState.CONNECTED
    assert window.sidebar.connect_button.text() == "Disconnect"
    window.sidebar.connect_button.click()
    assert window.vm.link_state is LinkState.DISCONNECTED


def test_theme_toggle_is_remembered(window):
    assert window.theme.name == "dark"
    window.toggle_theme()
    assert window.theme.name == "light"
    assert window.settings.value("theme") == "light"


def test_canvas_renders(window):
    window.vm.set_ink(True)
    for x in range(20, 40):
        window.vm.move_pen_to((x, 140))
    image = window.canvas.grab().toImage()
    assert not image.isNull()
    assert window.canvas._ink.elementCount() == 21  # set_ink start point + 20 moves


def test_smoothed_drag_glides_to_the_mouse(window):
    window.smoother.set_smoothing(0.5)
    canvas = window.canvas
    window.vm.move_pen_to((25, 150))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, -20, 140))
    assert window.vm.pose.end_point == (25, 150)  # lags behind at first
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, -20, 140))
    wait_until(lambda: not window.smoother.is_active)
    assert window.vm.pose.end_point == pytest.approx((-20, 140), abs=1)


def test_record_and_replay(window, tmp_path):
    vm, recorder = window.vm, window.recorder
    vm.move_pen_to((0, 140))
    window.toggle_recording()
    vm.set_ink(True)
    for x in range(0, 41, 2):
        vm.move_pen_to((x, 140))
        QTest.qWait(5)
    vm.set_ink(False)
    window.toggle_recording()
    assert recorder.has_take
    assert window.sidebar.play_button.isEnabled()

    vm.clear_trail()
    vm.move_pen_to((30, 100))
    recorder.set_speed(4.0)
    window.toggle_playback()
    wait_until(lambda: recorder.state.value == "idle")
    assert vm.pose.end_point == pytest.approx((40, 140))
    assert len(vm.trail) >= 20  # the stroke was redrawn
    assert vm.ink is False  # ink restored after playback

    path = tmp_path / "take.motion.json"
    recorder.save(path)
    recorder.clear()
    assert not recorder.has_take
    assert recorder.load(path) == []
    assert recorder.has_take


# ------------------------------------------------------------- canvas input
def send_wheel(widget, pos: QPointF, delta: int, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    event = QWheelEvent(
        pos,
        pos,
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def test_wheel_zooms_around_the_cursor(window):
    canvas = window.canvas
    scale = canvas.view.scale
    cursor = QPointF(screen_point(window, 60, 120))
    send_wheel(canvas, cursor, 120)
    assert canvas.view.scale > scale
    assert canvas.view.to_world(cursor.x(), cursor.y()) == pytest.approx((60, 120), abs=0.5)


def test_plus_minus_keys_zoom(window):
    canvas = window.canvas
    scale = canvas.view.scale
    QTest.keyClick(canvas, Qt.Key.Key_Plus)
    assert canvas.view.scale == pytest.approx(scale * 1.25)
    QTest.keyClick(canvas, Qt.Key.Key_Minus)
    assert canvas.view.scale == pytest.approx(scale)
    QTest.keyClick(canvas, Qt.Key.Key_A)  # not a canvas key: ignored
    QTest.keyRelease(canvas, Qt.Key.Key_A)
    assert canvas.view.scale == pytest.approx(scale)


def test_fit_view_animates_back(window):
    canvas = window.canvas
    fitted = (canvas.view.scale, canvas.view.center_x, canvas.view.center_y)
    QTest.keyClick(canvas, Qt.Key.Key_Plus)
    canvas.fit_view()
    canvas.fit_view()  # a second request restarts the running animation
    wait_until(lambda: canvas.view.scale == pytest.approx(fitted[0]))
    assert (canvas.view.center_x, canvas.view.center_y) == pytest.approx(fitted[1:])


def test_right_double_click_fits(window):
    canvas = window.canvas
    QTest.keyClick(canvas, Qt.Key.Key_Plus)
    zoomed = canvas.view.scale
    QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton, pos=QPoint(300, 300))  # left: no fit
    assert canvas.view.scale == zoomed
    QTest.mouseDClick(canvas, Qt.MouseButton.RightButton, pos=QPoint(300, 300))
    wait_until(lambda: canvas.view.scale < zoomed)


def test_space_drag_pans(window):
    canvas = window.canvas
    pose = window.vm.pose
    centre_x = canvas.view.center_x
    QTest.keyPress(canvas, Qt.Key.Key_Space)
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(300, 300))
    QTest.mouseMove(canvas, QPoint(360, 300))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(360, 300))
    QTest.keyRelease(canvas, Qt.Key.Key_Space)
    assert canvas.view.center_x < centre_x
    assert window.vm.pose == pose
    assert not canvas._space_held


def test_alt_nudge_is_fine(window):
    window.vm.move_pen_to((30, 140))
    QTest.keyClick(window.canvas, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    assert window.vm.pose.end_point == pytest.approx((29.9, 140))


def test_hover_shows_the_cursor_position(window):
    canvas = window.canvas
    QTest.mouseMove(canvas, screen_point(window, 40, 130))
    x, y = (
        float(v) for v in window.cursor_status.text().removeprefix("Cursor").removesuffix("mm").split(",")
    )
    assert (x, y) == pytest.approx((40, 130), abs=0.5)  # within a pixel
    canvas.grab()  # hover label inside the canvas
    corner = QPoint(canvas.width() - 4, canvas.height() - 4)  # out of reach, label flips inwards
    QTest.mouseMove(canvas, corner)
    canvas.grab()
    QApplication.sendEvent(canvas, QEvent(QEvent.Type.Leave))
    assert window.cursor_status.text() == ""
    assert canvas._hover is None


def test_dragging_out_of_reach_shows_the_target(window):
    canvas = window.canvas
    window.vm.move_pen_to((25, 150))
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, 25, 400))
    assert window.vm.target == pytest.approx((25, 400), abs=1)
    assert not canvas.grab().toImage().isNull()  # draws the red ✖ and the dashed line
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, 25, 400))
    assert window.vm.target is None


def test_smoothing_string_is_drawn_while_the_pen_lags(window):
    canvas = window.canvas
    window.smoother.set_smoothing(1.0)
    window.vm.move_pen_to((25, 150))
    pen = screen_point(window, 25, 150)
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=pen)  # grab the pen itself
    QTest.mouseMove(canvas, pen + QPoint(1, 0))  # target 1 px away: too short to draw
    canvas.grab()
    QTest.mouseMove(canvas, screen_point(window, -40, 150))
    assert window.smoother.target is not None
    canvas.grab()  # line + circle from the pen to the target
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=screen_point(window, -40, 150))
    window.smoother.cancel()


def test_layer_switches(window):
    sidebar, canvas = window.sidebar, window.canvas
    for switch, layer in (
        (sidebar.workspace_switch, "show_workspace"),
        (sidebar.singularity_switch, "show_singularity"),
        (sidebar.ghost_switch, "show_ghost"),
    ):
        switch.click()
        assert getattr(canvas, layer) is False
        canvas.grab()
        switch.click()
        assert getattr(canvas, layer) is True


# ------------------------------------------------------------- motor dials
def test_dial_mouse_wheel_and_keys(window):
    vm, dial = window.vm, window.sidebar.dial_1
    vm.move_pen_to((30, 140))
    angle = vm.pose.motor_angles[0]
    send_wheel(dial, QPointF(10, 10), 120, Qt.KeyboardModifier.ShiftModifier)  # +5°
    assert vm.pose.motor_angles[0] == pytest.approx(angle + math.radians(5))
    dial.setFocus()
    QTest.keyClick(dial, Qt.Key.Key_Down)  # -0.5°
    assert vm.pose.motor_angles[0] == pytest.approx(angle + math.radians(4.5))
    QTest.keyClick(dial, Qt.Key.Key_A)  # ignored
    dial.grab()  # focus ring

    centre, radius = dial._ring()
    point_at = lambda degrees: QPoint(  # noqa: E731
        round(centre.x() + radius * math.cos(math.radians(degrees))),
        round(centre.y() - radius * math.sin(math.radians(degrees))),
    )
    target = math.degrees(vm.pose.motor_angles[0]) + 3
    QTest.mousePress(dial, Qt.MouseButton.LeftButton, pos=point_at(target))
    QTest.mouseMove(dial, point_at(target + 2))
    QTest.mouseRelease(dial, Qt.MouseButton.LeftButton, pos=point_at(target + 2))
    assert math.degrees(vm.pose.motor_angles[0]) == pytest.approx(target + 2, abs=1)
    QTest.mouseMove(dial, point_at(target - 10))  # no button: does not turn
    assert math.degrees(vm.pose.motor_angles[0]) == pytest.approx(target + 2, abs=1)
    QTest.mousePress(dial, Qt.MouseButton.RightButton, pos=point_at(target - 10))  # only left turns
    assert math.degrees(vm.pose.motor_angles[0]) == pytest.approx(target + 2, abs=1)

    QApplication.sendEvent(dial, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    assert dial._hovered
    QApplication.sendEvent(dial, QEvent(QEvent.Type.Leave))
    assert not dial._hovered


def test_rejected_dial_angle_flashes_and_snaps_back(window):
    vm, sidebar = window.vm, window.sidebar
    vm.move_pen_to((30, 140))
    angles = vm.pose.motor_angles
    sidebar.dial_1.angleEdited.emit(math.radians(270))  # arm into the table: rejected
    assert vm.pose.motor_angles == angles
    assert sidebar.angle_1_input.value() == pytest.approx(math.degrees(angles[0]), abs=0.05)
    wait_until(lambda: 0 < sidebar.dial_1._error_level < 1)  # the red flash is fading


def test_unchanged_pen_input_does_nothing(window):
    poses = []
    window.vm.poseChanged.connect(poses.append)
    window.sidebar._on_pen_edited()  # editingFinished without a change
    assert poses == []


# ------------------------------------------------------------- main window
def test_window_geometry_and_settings_are_restored(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    first = create_main_window(Config(), settings, FakeLink())
    first.resize(700, 500)  # fits the 800x600 offscreen screen (restoreGeometry clamps)
    first.smoother.set_smoothing(0.7)
    first.recorder.set_speed(2.0)
    first.recorder.set_loop(True)
    first.show()
    first.vm.connect_link()
    first.close()
    assert first.vm.link_state is LinkState.DISCONNECTED  # closing disconnects

    second = create_main_window(Config(), settings, FakeLink())
    assert (second.width(), second.height()) == (700, 500)
    assert second.smoother.smoothing == pytest.approx(0.7)
    assert (second.recorder.speed, second.recorder.loop) == (2.0, True)


def test_broken_settings_fall_back_to_defaults(qapp, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("smoothing", "lots")
    settings.setValue("replay_speed", 3.0)  # not one of the offered speeds
    window = create_main_window(Config(), settings, FakeLink())
    assert window.smoother.smoothing == 0.3
    assert window.recorder.speed == 1.0


def record_take(window) -> None:
    window.vm.move_pen_to((0, 140))
    window.toggle_recording()
    for x in range(0, 21, 5):
        window.vm.move_pen_to((x, 140))
    window.toggle_recording()


class FakeDialogs:
    """Replaces QFileDialog: returns a prepared answer instead of opening a dialog."""

    def __init__(self, path) -> None:
        self.path = str(path)

    def getSaveFileName(self, *_args):  # noqa: N802 - Qt's name
        return self.path, ""

    def getOpenFileName(self, *_args):  # noqa: N802 - Qt's name
        return self.path, ""


def test_record_and_play_ignore_each_other(window):
    record_take(window)
    window.toggle_playback()
    window.toggle_recording()  # ignored while playing
    assert window.recorder.state.value == "playing"
    window.recorder.stop()
    window.toggle_recording()
    window.toggle_playback()  # ignored while recording
    assert window.recorder.state.value == "recording"
    window.recorder.stop()


def test_save_recording(window, tmp_path, monkeypatch):
    tmp_path = tmp_path / "takes"  # keep the settings file out of the way
    tmp_path.mkdir()
    window.settings.setValue("recording_dir", str(tmp_path))
    dialogs = FakeDialogs("")
    monkeypatch.setattr(main_window, "QFileDialog", dialogs)
    window.save_recording()  # nothing recorded: nothing to save
    record_take(window)
    window.save_recording()  # dialog cancelled
    assert list(tmp_path.iterdir()) == []

    dialogs.path = str(tmp_path / "missing" / "take.motion.json")
    window.save_recording()
    assert window.statusBar().currentMessage().startswith("Saving failed")

    dialogs.path = str(tmp_path / "sub" / "take.motion.json")
    (tmp_path / "sub").mkdir()
    window.save_recording()
    assert (tmp_path / "sub" / "take.motion.json").exists()
    assert window.settings.value("recording_dir") == str(tmp_path / "sub")
    assert "saved" in window.statusBar().currentMessage()


def test_open_recording(window, tmp_path, monkeypatch):
    window.settings.setValue("recording_dir", str(tmp_path))
    dialogs = FakeDialogs("")
    monkeypatch.setattr(main_window, "QFileDialog", dialogs)
    record_take(window)
    take = tmp_path / "take.motion.json"
    window.recorder.save(take)
    data = json.loads(take.read_text())
    data["lengths"] = [90, 100, 100, 100, 50]
    take.write_text(json.dumps(data))
    window.recorder.clear()

    window.open_recording()  # dialog cancelled
    assert not window.recorder.has_take

    bad = tmp_path / "bad.motion.json"
    bad.write_text("not json")
    dialogs.path = str(bad)
    window.open_recording()
    assert window.statusBar().currentMessage().startswith("Could not open recording")

    dialogs.path = str(take)
    window.open_recording()
    assert window.recorder.has_take
    assert "Loaded take.motion.json" in window.statusBar().currentMessage()
    assert "arm lengths" in window.statusBar().currentMessage()  # the geometry warning is shown

    window.toggle_playback()
    window.open_recording()  # ignored while playing
    assert window.recorder.state.value == "playing"
    window.recorder.stop()


def test_run_starts_the_event_loop(monkeypatch):
    calls = []

    class FakeApp:
        def setApplicationName(self, name):  # noqa: N802 - Qt's name
            calls.append(name)

        def exec(self):
            return 7

    class FakeWindow:
        def show(self):
            calls.append("shown")

    monkeypatch.setattr(app_module, "QApplication", SimpleNamespace(instance=FakeApp))
    monkeypatch.setattr(app_module, "create_main_window", lambda config: FakeWindow())
    assert app_module.run(Config()) == 7
    assert calls == ["Writing Robot", "shown"]


def test_robot_info_line(window):
    from src.gui.motor_link import RobotInfo
    from src.gui.sidebar import _robot_info_text

    label = window.sidebar.robot_label
    assert label.isHidden()
    window.vm.robotInfoChanged.emit(RobotInfo(frames_sent=3))
    assert not label.isHidden() and label.objectName() == "ErrorText"
    assert "No answer from the robot yet (sent 3 · received 0)" in label.text()

    answering = RobotInfo(5, 4, (0, 1), (12, 34), (4, 4), 0.2)
    window.vm.robotInfoChanged.emit(answering)
    assert label.objectName() == "Mono"
    assert label.text() == "Robot answers · sent 5 · received 4\nfirmware 0.1 · 1/16 step · steps L 12 R 34"

    moving = RobotInfo(5, 4, (0, 2), None, None, 0.1, queue_free=20, queue_size=32, moving=True, pending=7)
    assert _robot_info_text(moving) == (
        "Robot answers · sent 5 · received 4\nfirmware 0.2\nqueue 12/32 · 7 waiting in the app · moving"
    )
    idle = RobotInfo(5, 4, None, None, None, 0.1, queue_free=32, queue_size=32, moving=False)
    assert _robot_info_text(idle).endswith("\nqueue 0/32")

    limited = RobotInfo(5, 4, None, None, None, 0.1, motion=(3000, 20000))
    assert _robot_info_text(limited).endswith("\nlimits 3000 steps/s · 20000 steps/s²")
    waiting = RobotInfo(5, 4, None, None, None, 0.1, motion=(3000, 5000), motion_pending=True)
    assert _robot_info_text(waiting).endswith("5000 steps/s² · new ones when stopped")

    window.vm.robotInfoChanged.emit(RobotInfo(9, 4, seconds_since_reply=5.0))
    assert label.objectName() == "ErrorText"
    assert _robot_info_text(RobotInfo(9, 4, seconds_since_reply=5.0)) == "Robot silent for 5 s (sent 9 · received 4)"

    window.vm.robotInfoChanged.emit(None)
    assert label.isHidden()


def test_speed_card_sets_the_robot_limits(window):
    sidebar = window.sidebar
    assert (sidebar.max_velocity_input.value(), sidebar.acceleration_input.value()) == window.vm.motion_limits
    assert sidebar.speed_hint.text() == "Arm: 90 °/s, 600 °/s² · full speed after 150 ms"
    sidebar.max_velocity_input.setValue(6000)
    sidebar.max_velocity_input.editingFinished.emit()
    assert window.vm.motion_limits == (6000, 20000)
    assert sidebar.speed_hint.text().startswith("Arm: 180 °/s")
    window.vm.set_motion_limits(1200, 12000)  # from elsewhere: the inputs follow
    assert (sidebar.max_velocity_input.value(), sidebar.acceleration_input.value()) == (1200, 12000)


def test_toggle_switch_paints_off_and_on(window):
    """The switches sit below the fold of the sidebar, so draw one on its own."""
    switch = window.sidebar.ink_switch
    for checked in (False, True):
        switch._on_animate(float(checked))
        assert not switch.grab().isNull()
