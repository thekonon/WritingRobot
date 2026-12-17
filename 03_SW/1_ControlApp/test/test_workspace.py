from PySide6.QtCore import QPointF

from src.config import RobotConfig
from src.gui.canvas.workspace import reachable_area
from src.mechanics.robot import Robot


def test_reachable_area_has_a_hole_when_arm_segments_differ():
    """With l1 != l2 the left arm can't fold onto its motor: a disc around O is unreachable."""
    robot = Robot(RobotConfig(lengths=(100, 60, 100, 60, 50), initial_position=(25, 120)))
    area = reachable_area(robot)
    assert area.contains(QPointF(25, 120))
    assert not area.contains(QPointF(5, 5))  # inside the 40 mm hole
