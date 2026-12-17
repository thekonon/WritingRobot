import logging

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt
from PySide6.QtWidgets import QGraphicsScene, QVBoxLayout, QWidget

from ..logger import get_logger
from ..mechanics.robot import Point, Robot


class DrawingWidget(QWidget):
    """Canvas showing the robot. Left click toggles follow mode: the pen tip follows the mouse."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.logger: logging.Logger = get_logger()
        self.logger.info("Drawing object being created")

        self.setMinimumSize(200, 200)

        self.plot_widget = pg.PlotWidget(background="White")
        self.plot_widget.setLabel("left", "Y")
        self.plot_widget.setLabel("bottom", "X")
        self.plot_widget.showGrid(x=True, y=True)
        self.plot_widget.setXRange(-150, 200)
        self.plot_widget.setYRange(-50, 300)
        self.plot_widget.setMouseEnabled(x=False, y=False)

        layout = QVBoxLayout(self)
        layout.addWidget(self.plot_widget)

        # Items redrawn on every pose change
        self.dynamic_items: list[pg.GraphicsObject] = []

        self.robot: Robot | None = None
        self.is_mouse_pressed = False
        scene: QGraphicsScene = self.plot_widget.scene()
        scene.sigMouseMoved.connect(self.on_mouse_dragged)  # pyright: ignore[reportAttributeAccessIssue]
        scene.sigMouseClicked.connect(self.on_mouse_pressed)  # pyright: ignore[reportAttributeAccessIssue]

    def set_robot(self, robot: Robot) -> None:
        self.robot = robot
        self._draw_limits()

    def draw_robot(self, unreachable_target: Point | None = None) -> None:
        """Draw the robot; mark an unreachable mouse target with a red cross."""
        assert self.robot is not None, "set_robot() must be called first"
        self._clear_plot()
        lengths = self.robot.lengths
        points = self.robot.get_points()

        self.plot_line(points[0], points[1], {})
        self.plot_line(points[1], points[2], {})
        self.plot_line(points[3], points[4], {})
        self.plot_line(points[4], points[5], {})

        # Paths of the two elbows
        self.plot_circle((0, 0), lengths[0], {})
        self.plot_circle((lengths[4], 0), lengths[2], {})

        if unreachable_target is not None:
            marker = pg.ScatterPlotItem(
                [unreachable_target[0]], [unreachable_target[1]],
                symbol="x", size=14, pen=pg.mkPen("red", width=2), brush="red",
            )
            self.plot_widget.addItem(marker)
            self.dynamic_items.append(marker)

    def _draw_limits(self) -> None:
        """Static items: singular boundary and reach circles of both arms."""
        assert self.robot is not None
        lengths = self.robot.lengths
        for segment in self.robot.get_limits():
            xs, ys = zip(*segment)
            self.plot_widget.addItem(pg.PlotDataItem(list(xs), list(ys), pen=pg.mkPen("red", width=2)))

        self.plot_circle((0, 0), lengths[0] + lengths[1], {"dash": [5, 5]}, dynamic=False)
        self.plot_circle((lengths[4], 0), lengths[2] + lengths[3], {"dash": [30, 30]}, dynamic=False)

    def plot_line(self, start: Point, end: Point, line_settings: dict, dynamic: bool = True) -> None:
        """Add a line to be drawn."""
        pen = pg.mkPen(color=line_settings.get("color", "red"), width=line_settings.get("width", 2))
        line = pg.PlotDataItem([start[0], end[0]], [start[1], end[1]], pen=pen)
        self.plot_widget.addItem(line)
        if dynamic:
            self.dynamic_items.append(line)

    def plot_circle(
        self,
        center: Point,
        radius: float,
        line_settings: dict,
        starting_angle: float = 0,
        ending_angle: float = 2 * np.pi,
        dynamic: bool = True,
    ) -> None:
        """Add a circle to be drawn."""
        pen_color = line_settings.get("color", "black")
        pen_width = line_settings.get("width", 2)
        dash_pattern = line_settings.get("dash", None)

        if dash_pattern:
            pen = pg.mkPen(color=pen_color, width=pen_width, style=Qt.PenStyle.CustomDashLine)
            pen.setDashPattern(dash_pattern)
        else:
            pen = pg.mkPen(color=pen_color, width=pen_width)

        t = np.linspace(starting_angle, ending_angle, 100)
        x = center[0] + radius * np.cos(t)
        y = center[1] + radius * np.sin(t)

        circle_item = pg.PlotCurveItem(x, y, pen=pen)
        self.plot_widget.addItem(circle_item)
        if dynamic:
            self.dynamic_items.append(circle_item)

    def _clear_plot(self) -> None:
        """Remove the items drawn by draw_robot (static limits stay)."""
        for item in self.dynamic_items:
            self.plot_widget.removeItem(item)
        self.dynamic_items.clear()

    def on_mouse_dragged(self, pos: QPointF) -> None:
        """Slot for mouse movement: in follow mode, move the pen tip to the mouse."""
        if not self.is_mouse_pressed or self.robot is None:
            return
        plot_item = self.plot_widget.plotItem
        if plot_item is None or plot_item.vb is None:
            raise ValueError("Plot view box was not found")
        mouse_point = plot_item.vb.mapSceneToView(pos)
        target: Point = (mouse_point.x(), mouse_point.y())
        try:
            self.robot.set_end_point(target)
        except ValueError:
            # Out of reach: keep the last valid pose, show where the mouse is
            self.draw_robot(unreachable_target=target)
            return
        self.draw_robot()

    def on_mouse_pressed(self, event) -> None:
        """Left click toggles follow mode."""
        if event.button() == Qt.MouseButton.LeftButton:
            self.is_mouse_pressed = not self.is_mouse_pressed
