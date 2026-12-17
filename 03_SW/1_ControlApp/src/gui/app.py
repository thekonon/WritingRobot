"""Composition root: the one place where the concrete objects are created and plugged together."""

import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from ..config import Config
from ..mechanics.robot import Robot
from .main_window import MainWindow
from .motor_link import CanMotorLink, MotorLink, RttMotorLink, SerialMotorLink
from .recording import MotionRecorder
from .smoothing import PenSmoother
from .view_model import RobotViewModel

# Names shown in the Connection card, by config.connection.link
LINK_NAMES: dict[str, str] = {"can": "CAN", "serial": "UART", "rtt": "RTT (ST-Link)"}


def create_links(config: Config) -> dict[str, MotorLink]:
    """Every link the user can pick from, by display name."""
    return {
        LINK_NAMES["can"]: CanMotorLink(config.can),
        LINK_NAMES["serial"]: SerialMotorLink(config.serial, config.motor),
        LINK_NAMES["rtt"]: RttMotorLink(config.rtt, config.motor),
    }


def create_main_window(
    config: Config,
    settings: QSettings | None = None,
    link: MotorLink | None = None,
) -> MainWindow:
    """Build the full GUI. Tests pass their own settings file and a fake link."""
    robot = Robot(config.robot)
    if link is not None:
        view_model = RobotViewModel(robot, link, motion=config.motion, motor=config.motor)
    else:
        links = create_links(config)
        view_model = RobotViewModel(
            robot, links[LINK_NAMES[config.connection.link]], links=links, motion=config.motion, motor=config.motor
        )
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
