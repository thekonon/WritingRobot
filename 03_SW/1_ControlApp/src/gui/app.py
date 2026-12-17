"""Composition root: the one place where the concrete objects are created and plugged together."""

import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from ..config import Config
from ..mechanics.robot import Robot
from .main_window import MainWindow
from .motor_link import CanMotorLink, MotorLink
from .recording import MotionRecorder
from .smoothing import PenSmoother
from .view_model import RobotViewModel


def create_main_window(
    config: Config,
    settings: QSettings | None = None,
    link: MotorLink | None = None,
) -> MainWindow:
    """Build the full GUI. Tests pass their own settings file and a fake link."""
    robot = Robot(config.robot)
    view_model = RobotViewModel(robot, link or CanMotorLink(config.can))
    smoother = PenSmoother(view_model)
    recorder = MotionRecorder(view_model)
    window = MainWindow(
        config, view_model, smoother, recorder, settings or QSettings("WritingRobot", "ControlApp")
    )
    for helper in (view_model, smoother, recorder):
        helper.setParent(window)  # tie their lifetime to the window
    return window


def run(config: Config) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Writing Robot")
    window = create_main_window(config)
    window.show()
    return app.exec()
