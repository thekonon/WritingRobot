"""Smoke tests of the real widgets, headless (QT_QPA_PLATFORM=offscreen, see conftest.py)."""

import math

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from src.config import Config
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
