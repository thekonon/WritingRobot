"""MainWindow: lays out canvas + sidebar + status bar and wires the views together."""

import math

from PySide6.QtCore import QByteArray, QSettings
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMainWindow, QWidget

from ..config import Config
from ..mechanics.robot import Point
from .canvas.robot_canvas import RobotCanvas
from .sidebar import Sidebar
from .theme import THEMES, Theme, build_stylesheet
from .view_model import Pose, RobotViewModel

HINT = "Drag: move pen  ·  Right-drag / Space+drag: pan  ·  Wheel: zoom  ·  F: fit  ·  Arrows: nudge"


class MainWindow(QMainWindow):
    def __init__(self, config: Config, view_model: RobotViewModel, settings: QSettings) -> None:
        super().__init__()
        self.config = config
        self.vm = view_model
        self.settings = settings
        theme_name = str(settings.value("theme", config.app.theme))
        self.theme: Theme = THEMES.get(theme_name, THEMES[config.app.theme])

        self.setWindowTitle(config.app.title)
        self.resize(config.app.width, config.app.height)
        self.setMinimumSize(640, 440)  # fits a 800x480 Raspberry Pi display

        root = QWidget()
        root.setObjectName("Root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(14)
        self.canvas = RobotCanvas(view_model, self.theme)
        self.sidebar = Sidebar(view_model, self.theme)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.sidebar)
        self.setCentralWidget(root)

        self._build_status_bar()
        self._wire()
        self._build_shortcuts()
        self.apply_theme(self.theme)

        geometry = settings.value("geometry")
        if isinstance(geometry, QByteArray):
            self.restoreGeometry(geometry)
        self.canvas.setFocus()

    # ------------------------------------------------------------- building
    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.pen_status = QLabel()
        self.motor_status = QLabel()
        self.cursor_status = QLabel()
        self.zoom_status = QLabel()
        for label in (self.pen_status, self.motor_status, self.cursor_status):
            bar.addWidget(label)
        bar.addPermanentWidget(QLabel(HINT))
        bar.addPermanentWidget(self.zoom_status)

    def _wire(self) -> None:
        self.vm.poseChanged.connect(self._on_pose_changed)
        self.canvas.hoverChanged.connect(self._on_hover)
        self.canvas.viewChanged.connect(self._on_view_changed)
        self.sidebar.fitRequested.connect(self.canvas.fit_view)
        self.sidebar.layerToggled.connect(self.canvas.set_layer_visible)
        self.sidebar.themeToggleRequested.connect(self.toggle_theme)
        self._on_pose_changed(self.vm.pose)
        self._on_hover(None)

    def _build_shortcuts(self) -> None:
        shortcuts = {
            "F": self.canvas.fit_view,
            "I": lambda: self.vm.set_ink(not self.vm.ink),
            "Ctrl+E": self.vm.clear_trail,
            "Ctrl+T": self.toggle_theme,
            "Ctrl+Q": self.close,
        }
        for keys, action in shortcuts.items():
            QShortcut(QKeySequence(keys), self, activated=action)

    # --------------------------------------------------------------- theming
    def toggle_theme(self) -> None:
        self.apply_theme(THEMES["light" if self.theme.name == "dark" else "dark"])

    def apply_theme(self, theme: Theme) -> None:
        self.theme = theme
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(build_stylesheet(theme))
        self.canvas.set_theme(theme)
        self.sidebar.set_theme(theme)
        self.settings.setValue("theme", theme.name)

    # ---------------------------------------------------------------- status
    def _on_pose_changed(self, pose: Pose) -> None:
        x, y = pose.end_point
        self.pen_status.setText(f"Pen  {x:.1f}, {y:.1f} mm")
        a1, a2 = (math.degrees(a) for a in pose.motor_angles)
        self.motor_status.setText(f"φ1 {a1:.2f}°   φ3 {a2:.2f}°")

    def _on_view_changed(self, scale: float) -> None:
        """Zoom in % of real size: 100 % = 1 mm of robot is 1 mm on the monitor."""
        px_per_mm = self.logicalDpiX() / 25.4
        self.zoom_status.setText(f"Zoom {scale / px_per_mm * 100:.0f} %")

    def _on_hover(self, point: Point | None) -> None:
        self.cursor_status.setText("" if point is None else f"Cursor  {point[0]:.1f}, {point[1]:.1f} mm")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.settings.setValue("geometry", self.saveGeometry())
        if self.vm.link.is_connected:
            self.vm.disconnect_link()
        super().closeEvent(event)
