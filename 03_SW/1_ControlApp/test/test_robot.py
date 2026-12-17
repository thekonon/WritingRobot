import math

import pytest

from src.config import RobotConfig
from src.mechanics.circle import Circle
from src.mechanics.robot import Robot


def make_robot(lengths=(100, 100, 100, 100, 50), initial_position=(25, 150)) -> Robot:
    return Robot(RobotConfig(lengths=lengths, initial_position=initial_position))


def reachable_grid(robot: Robot, step: int = 5):
    """All grid points (step mm) the robot can reach."""
    points = []
    for x in range(-150, 201, step):
        for y in range(-50, 201, step):
            try:
                robot._solve((x, y))
            except ValueError:
                continue
            points.append((float(x), float(y)))
    return points


def test_default_config_is_used():
    robot = Robot()
    assert robot.lengths == RobotConfig().lengths
    assert robot.get_end_point() == RobotConfig().initial_position


def test_set_end_point():
    robot = make_robot()
    robot.set_end_point([100, 100])
    assert robot.get_end_point() == (100, 100)


def test_lengths_from_config():
    robot = make_robot(lengths=(80, 90, 100, 110, 50))
    assert robot.lengths == (80, 90, 100, 110, 50)


@pytest.mark.parametrize(
    "lengths, end_point, expected",
    [
        ((100, 100, 100, 100, 50), [100, 100], [1.57, 0.00, 0.13, 2.08]),
        ((100, 100, 100, 100, 50), [25, 150], [2.11, 0.70, 1.02, 2.44]),
        ((100, 100, 100, 50, 50), [42.5, 135], [2.00, 0.48, 1.32, 2.27]),
        ((80, 100, 100, 50, 50), [42.5, 135], [2.00, 0.7, 1.30, 2.3]),
        ((90, 100, 110, 120, 50), [25, 10], [2.2, 5.6, 0.9, 3.8]),
        ((90, 100, 110, 120, 50), [25, -10], [1.4, 4.8, 1.7, 4.6]),
        ((90, 100, 110, 120, 50), [-10, -10], [6.22, 3.2, 1.84, 4.35]),
    ],
)
def test_calculate_angles(lengths, end_point, expected):
    robot = make_robot(lengths, end_point)
    assert pytest.approx(robot._internal_angles, rel=0.04, abs=1e-9) == expected


@pytest.mark.parametrize(
    "lengths, end_point",
    [
        ((0, 0, 0, 0, 0), (0, 0)),  # zero lengths
        ((-100, 100, 100, 100, 50), (100, 100)),  # negative length
        ((100, 100, 100, 100), (100, 100)),  # missing length
    ],
)
def test_invalid_config_raises(lengths, end_point):
    with pytest.raises(ValueError):
        make_robot(lengths, end_point)


@pytest.mark.parametrize("end_point", [(500, 500), (1000, 1000), (0, 0)])
def test_unreachable_initial_position_raises(end_point):
    with pytest.raises(ValueError):
        make_robot(initial_position=end_point)


def test_angles_are_normalised():
    robot = make_robot()
    for point in reachable_grid(robot, step=10):
        robot.set_end_point(point)
        assert all(0 <= angle < math.tau for angle in robot._internal_angles)


def test_failed_set_end_point_keeps_state():
    """B-01: an unreachable point must not change the robot."""
    robot = make_robot()
    end_point = robot.get_end_point()
    angles = list(robot._internal_angles)
    with pytest.raises(ValueError):
        robot.set_end_point([500, 500])
    assert robot.get_end_point() == end_point
    assert robot._internal_angles == angles


@pytest.mark.parametrize("lengths", [(100, 100, 100, 100, 50), (80, 90, 100, 110, 50)])
def test_arm_tips_meet(lengths):
    """B-02: left and right arm tips coincide for every reachable point."""
    robot = make_robot(lengths, (25, 120))
    for point in reachable_grid(robot):
        robot.set_end_point(point)
        points = robot.get_points()
        assert math.dist(points[2], points[5]) < 1e-6
        assert math.dist(points[2], point) < 1e-6


def _roundtrip(lengths, min_y):
    robot = make_robot(lengths, (25, 120))
    for point in reachable_grid(robot):
        if point[1] < min_y:
            continue
        robot.set_end_point(point)
        motor_1, motor_2 = robot.get_motor_angles()
        robot.set_motor_angles(motor_1, motor_2)
        assert math.dist(robot.get_end_point(), point) < 1e-6, point


@pytest.mark.parametrize("lengths", [(100, 100, 100, 100, 50), (80, 90, 100, 110, 50)])
def test_forward_inverse_roundtrip_working_area(lengths):
    _roundtrip(lengths, min_y=70)


@pytest.mark.parametrize("lengths", [(100, 100, 100, 100, 50), (80, 90, 100, 110, 50)])
def test_forward_inverse_roundtrip_everywhere(lengths):
    """B-08: FK must return the pose IK produced, also near and below the motors."""
    _roundtrip(lengths, min_y=-math.inf)


def test_set_motor_angles_none_keeps_angle():
    robot = make_robot()
    motor_1, motor_2 = robot.get_motor_angles()
    robot.set_motor_angles(None, None)
    assert robot.get_motor_angles() == pytest.approx((motor_1, motor_2))
    robot.set_motor_angles(motor_1 + 0.05, None)
    assert robot.get_motor_angles() == pytest.approx((motor_1 + 0.05, motor_2))


@pytest.mark.parametrize("args", [("invalid", 1.0), (1.0, "invalid"), ("a", "b")])
def test_set_motor_angles_invalid_type(args):
    robot = make_robot()
    with pytest.raises(ValueError, match="must be float / int / None"):
        robot.set_motor_angles(*args)


def test_set_motor_angles_unreachable_keeps_state():
    robot = make_robot()
    end_point = robot.get_end_point()
    with pytest.raises(ValueError):
        robot.set_motor_angles(math.pi, 0)  # elbows 250 mm apart, arms reach 200 mm
    assert robot.get_end_point() == end_point


@pytest.mark.parametrize("lengths", [(100, 100, 100, 100, 50), (80, 90, 100, 110, 50)])
def test_limits_are_singular_poses_inside_reach(lengths):
    """P-12: each limit point has l2 and l4 collinear and lies inside both reach circles."""
    robot = make_robot(lengths, (25, 120))
    l1, l2, l3, l4, l5 = lengths
    segments = robot.get_limits()
    assert segments and all(segments)
    for segment in segments:
        for point in segment:
            assert math.hypot(*point) <= l1 + l2 + 1e-9
            assert math.hypot(point[0] - l5, point[1]) <= l3 + l4 + 1e-9
            # Find elbow A (|A| = l1, |M - A| = l2); extending A→M by l4 must land
            # on elbow C's circle around B (radius l3), i.e. l2 and l4 are collinear.
            candidates = Circle((0, 0), l1).intersection(Circle(point, l2))
            assert any(
                abs(
                    math.hypot(
                        a[0] + (point[0] - a[0]) * (l2 + l4) / l2 - l5,
                        a[1] + (point[1] - a[1]) * (l2 + l4) / l2,
                    )
                    - l3
                )
                < 1e-6
                for a in candidates
            )


def test_set_motor_angles_other_assembly_mode_raises():
    """Angles only reachable with an elbow folded inwards are rejected, state unchanged."""
    robot = make_robot()
    end_point = robot.get_end_point()
    with pytest.raises(ValueError, match="working mode"):
        robot.set_motor_angles(0.5, 0.5)  # left elbow folded inwards
    assert robot.get_end_point() == end_point


def test_set_end_point_needs_two_values():
    with pytest.raises(ValueError, match="2 elements"):
        make_robot().set_end_point((1, 2, 3))


def test_broken_state_is_reported(monkeypatch):
    """get_points warns when the two arm tips don't meet (only possible with a corrupted state)."""
    robot = make_robot()
    warnings = []
    monkeypatch.setattr(robot.logger, "warning", warnings.append)
    robot._internal_angles = [0.0, 0.0, 0.0, 0.0]
    robot.get_points()
    assert warnings and "do not meet" in warnings[0]


def test_fk_skips_a_candidate_that_ik_rejects(monkeypatch):
    robot = make_robot()
    phi1, phi3 = robot._internal_angles[0], robot._internal_angles[2]
    pen = robot.get_end_point()
    real_solve = robot._solve

    def solve_only_near_pen(point):
        if math.dist(point, pen) > 1:
            raise ValueError("rejected")
        return real_solve(point)

    monkeypatch.setattr(robot, "_solve", solve_only_near_pen)
    robot.set_motor_angles(phi1, phi3)
    assert robot.get_end_point() == pytest.approx(pen)


def test_singular_curve_without_gaps_is_one_closed_loop():
    robot = make_robot(lengths=(10, 100, 200, 100, 5), initial_position=(0, 100))
    segments = robot.get_limits()
    assert len(segments) == 1 and len(segments[0]) == 720


def test_singular_curve_is_not_split_at_angle_zero():
    """The sample for angle 0 lies inside a valid stretch: the tail is joined to the head."""
    robot = make_robot(lengths=(100, 100, 100, 100, 250), initial_position=(125, 150))
    segments = robot.get_limits()
    assert len(segments) == 1
    steps = [math.dist(a, b) for a, b in zip(segments[0], segments[0][1:])]
    assert max(steps) < 5  # continuous: no jump where the two parts were joined
