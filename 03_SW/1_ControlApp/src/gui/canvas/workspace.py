"""Workspace shapes as QPainterPaths in world coordinates (mm, y up)."""

from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath

from ...mechanics.robot import Robot


def _annulus(cx: float, cy: float, r_inner: float, r_outer: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), r_outer, r_outer)
    if r_inner > 0:
        hole = QPainterPath()
        hole.addEllipse(QPointF(cx, cy), r_inner, r_inner)
        path = path.subtracted(hole)
    return path


def reachable_area(robot: Robot) -> QPainterPath:
    """Exact reachable area: both arms can span the distance to the pen.

    Left arm:  |l1 - l2| <= |M - O| <= l1 + l2
    Right arm: |l3 - l4| <= |M - B| <= l3 + l4
    These are the same triangle inequalities the inverse kinematics checks,
    so the shaded area matches what the robot accepts. Using geometry (two
    annuli intersected) instead of sampling makes it exact and instant.
    """
    l1, l2, l3, l4, l5 = robot.lengths
    left = _annulus(0.0, 0.0, abs(l1 - l2), l1 + l2)
    right = _annulus(l5, 0.0, abs(l3 - l4), l3 + l4)
    return left.intersected(right).simplified()


def singular_boundary(robot: Robot) -> QPainterPath:
    """Curve where l2 and l4 are collinear (see Robot.get_limits)."""
    path = QPainterPath()
    for segment in robot.get_limits():
        path.moveTo(QPointF(*segment[0]))
        for point in segment[1:]:
            path.lineTo(QPointF(*point))
    return path
