import logging

from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..logger import get_logger
from ..mechanics.robot import Robot
from .control_panel import ControlPanelFactory, ControlPanelTypes
from .drawing_widget import DrawingWidget


class RobotGUI(QMainWindow):
    """Main window. Call show() after construction."""

    def __init__(self, config: Config | None = None) -> None:
        super().__init__()
        self.logger: logging.Logger = get_logger()
        self.logger.info("Robot GUI initializing started")
        self.config: Config = config or Config()

        self.drawing_widget: DrawingWidget = DrawingWidget()
        self._create_app()
        self.robot: Robot = Robot(self.config.robot)

        # Connect drawing widget and robot, then draw the initial pose
        self.drawing_widget.set_robot(self.robot)
        self.drawing_widget.draw_robot()

    def _create_app(self) -> None:
        """Creates the GUI for the app"""
        self.logger.info("App creating started")

        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.main_layout: QVBoxLayout = QVBoxLayout(self.central_widget)

        # Upper part: drawing canvas
        self.frame_draw = QFrame()
        self.frame_draw.setFrameShape(QFrame.Shape.StyledPanel)
        self.main_layout.addWidget(self.frame_draw)
        frame_draw_layout = QVBoxLayout(self.frame_draw)
        frame_draw_layout.addWidget(self.drawing_widget)

        # Lower part: control panels
        self.lower_hbox: QHBoxLayout = QHBoxLayout()
        self.main_layout.addLayout(self.lower_hbox)

        self.frame = QFrame()
        self.frame.setFrameShape(QFrame.Shape.StyledPanel)
        self.lower_hbox.addWidget(self.frame)

        self.frame2 = QFrame()
        self.frame2.setFrameShape(QFrame.Shape.StyledPanel)
        self.lower_hbox.addWidget(self.frame2)

        self.control_panel = ControlPanelFactory.create(ControlPanelTypes.BUTTONS)
        self.control_panel_2 = ControlPanelFactory.create(ControlPanelTypes.KNOBS)
        self.frame.setLayout(self.control_panel)
        self.frame2.setLayout(self.control_panel_2)

        self.setWindowTitle(self.config.app.title)
        self.resize(self.config.app.width, self.config.app.height)
