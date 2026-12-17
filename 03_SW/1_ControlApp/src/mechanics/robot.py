import logging
import math

from .mixins import RobotCalculationMixin
from .circle import Circle
from ..config import RobotConfig
from ..logger import get_logger

Point = tuple[float, float]

# Max. motor-angle mismatch [rad] when matching FK candidates against IK. Near fully
# folded (singular) poses IK amplifies rounding errors to ~1e-8..1e-5 rad; one microstep
# is 2π / (200 · 16 · 3) ≈ 6.5e-4 rad, so 1e-4 rad is still far below anything physical.
FK_ANGLE_TOLERANCE: float = 1e-4


def _normalize_angle(angle: float) -> float:
    """Wrap to [0, 2π); values a rounding error below 2π become 0."""
    angle %= math.tau
    if math.isclose(angle, math.tau, abs_tol=1e-9):
        return 0.0
    return angle


def _angle_distance(a: float, b: float) -> float:
    """Smallest absolute difference between two angles [rad]."""
    return abs((a - b + math.pi) % math.tau - math.pi)


class Robot(RobotCalculationMixin):
    """Planar five-bar robot, see docs/03_kinematics.md.

    Internal state: pen tip ``_r_m`` and absolute link angles
    ``_internal_angles = [φ1, φ2, φ3, φ4]``. Both always change together:
    a pose that cannot be reached raises ValueError and leaves the state untouched.
    """

    def __init__(self, config: RobotConfig | None = None) -> None:
        self.logger: logging.Logger = get_logger()
        self.config: RobotConfig = config or RobotConfig()
        self.logger.info(
            "Robot settings: l1..l5 = %s, initial position = %s",
            self.config.lengths,
            self.config.initial_position,
        )
        self._r_m: list[float]
        self._internal_angles: list[float]
        self._r_m, self._internal_angles = self._solve(self.config.initial_position)

    @property
    def lengths(self) -> tuple[float, float, float, float, float]:
        return self.config.lengths

    def set_motor_angles(
        self, angle_1: float | int | None, angle_2: float | int | None
    ) -> None:
        """
        Set wanted motor angles (φ1, φ3) in radians.
        Pass None to keep a motor's current angle.
        Raises ValueError if the resulting pose is not reachable.
        """
        if not isinstance(angle_1, (int, float)) and angle_1 is not None:
            raise ValueError("First input argument must be float / int / None")
        if not isinstance(angle_2, (int, float)) and angle_2 is not None:
            raise ValueError("Second input argument must be float / int / None")

        if angle_1 is None:
            angle_1 = self._internal_angles[0]
        if angle_2 is None:
            angle_2 = self._internal_angles[2]

        self.set_end_point(self._calculate_end_point(angle_1, angle_2))

    def get_motor_angles(self) -> tuple[float, float]:
        """Return a tuple of motor angles (φ1, φ3)"""
        return (self._internal_angles[0], self._internal_angles[2])

    def set_end_point(self, end_point: list[float] | tuple[float, float]) -> None:
        """Move the pen tip. Raises ValueError (state unchanged) if unreachable."""
        if len(end_point) != 2:
            raise ValueError("Input must be 2 elements long")
        self._r_m, self._internal_angles = self._solve(end_point)
        self.logger.debug("New end point %s", self._r_m)

    def get_end_point(self) -> Point:
        """Return a tuple of end - efector position"""
        return (self._r_m[0], self._r_m[1])

    def get_points(self) -> tuple[Point, Point, Point, Point, Point, Point]:
        """Return (O, A, M_left, B, C, M_right) for drawing."""
        l1, l2, l3, l4, l5 = self.config.lengths
        phi1, phi2, phi3, phi4 = self._internal_angles
        point_0: Point = (0.0, 0.0)
        point_1: Point = (l1 * math.cos(phi1), l1 * math.sin(phi1))
        point_2: Point = (point_1[0] + l2 * math.cos(phi2), point_1[1] + l2 * math.sin(phi2))
        point_3: Point = (l5, 0.0)
        point_4: Point = (point_3[0] + l3 * math.cos(phi3), point_3[1] + l3 * math.sin(phi3))
        point_5: Point = (point_4[0] + l4 * math.cos(phi4), point_4[1] + l4 * math.sin(phi4))
        error: float = math.dist(point_2, point_5)
        if error > 1e-6:
            self.logger.warning(f"Arm tips do not meet, error is {error} mm")
        return (point_0, point_1, point_2, point_3, point_4, point_5)

    def get_limits(self, samples: int = 720) -> list[list[Point]]:
        """Singular boundary of the workspace: poses where l2 and l4 are collinear.

        For each motor-1 angle, elbow A lies on circle(O, l1) and elbow C on
        circle(B, l3) at distance l2 + l4 from A (upper solution). The pen tip is
        then on segment A→C, at distance l2 from A.

        Returns continuous polylines (the curve breaks where no solution exists).
        """
        l1, l2, l3, l4, l5 = self.config.lengths
        circle_b = Circle((l5, 0.0), l3)
        ratio = l2 / (l2 + l4)

        segments: list[list[Point]] = []
        current: list[Point] = []
        first_sample_valid = False
        for i in range(samples):
            angle = math.tau * i / samples
            a = (l1 * math.cos(angle), l1 * math.sin(angle))
            try:
                c1, c2 = Circle(a, l2 + l4).intersection(circle_b)
            except ValueError:
                if current:
                    segments.append(current)
                    current = []
                continue
            if i == 0:
                first_sample_valid = True
            c = c1 if c1[1] >= c2[1] else c2
            current.append((a[0] + ratio * (c[0] - a[0]), a[1] + ratio * (c[1] - a[1])))
        if current:
            # The curve is closed: join the last segment with the first one
            if first_sample_valid and segments:
                segments[0] = current + segments[0]
            else:
                segments.append(current)
        return segments

    def _solve(self, end_point: list[float] | tuple[float, float]) -> tuple[list[float], list[float]]:
        """Inverse kinematics. Returns (end point, [φ1, φ2, φ3, φ4]) without touching state."""
        l1, l2, l3, l4, l5 = self.config.lengths
        x, y = float(end_point[0]), float(end_point[1])

        # Left arm: motor 1 at O = (0, 0), elbow on the outer (left) side
        rm_abs = math.hypot(x, y)
        alfa = self.law_of_cosine_angle(l2, l1, rm_abs)
        beta = self.law_of_cosine_angle(l1, l2, rm_abs)
        gamma = self.atan2(y, x)
        phi1 = gamma + alfa
        phi2 = gamma - beta

        # Right arm: motor 2 at B = (l5, 0), elbow on the outer (right) side
        rm_abs = math.hypot(x - l5, y)
        alfa = self.law_of_cosine_angle(l4, l3, rm_abs)
        beta = self.law_of_cosine_angle(l3, l4, rm_abs)
        gamma = self.atan2(y, x - l5)
        phi3 = gamma - alfa
        phi4 = gamma + beta

        angles = [_normalize_angle(angle) for angle in (phi1, phi2, phi3, phi4)]
        return [x, y], angles

    def _calculate_end_point(self, angle_1: float, angle_2: float) -> list[float]:
        """Forward kinematics: pen tip for motor angles (φ1, φ3).

        The pen is at one of the two intersections of circle(A, l2) and circle(C, l4)
        (pen "above" or "below" the line A→C). A candidate is valid if inverse
        kinematics (elbows-out working mode) gives back the same motor angles.
        If both are valid, the one nearest the current pen position wins: the real
        mechanism moves continuously and can't jump between the two.
        Raises ValueError if no candidate is valid.
        """
        l1, l2, l3, l4, l5 = self.config.lengths
        elbow_a = (l1 * math.cos(angle_1), l1 * math.sin(angle_1))
        elbow_c = (l5 + l3 * math.cos(angle_2), l3 * math.sin(angle_2))
        candidates = Circle(elbow_a, l2).intersection(Circle(elbow_c, l4))

        wanted = (_normalize_angle(angle_1), _normalize_angle(angle_2))
        valid: list[Point] = []
        for candidate in candidates:
            try:
                _, angles = self._solve(candidate)
            except ValueError:
                continue
            if all(
                _angle_distance(a, b) < FK_ANGLE_TOLERANCE for a, b in zip(wanted, (angles[0], angles[2]))
            ):
                valid.append(candidate)
        if not valid:
            raise ValueError("Motor angles are not reachable in the elbows-out working mode")
        current = self.get_end_point()
        return list(min(valid, key=lambda point: math.dist(point, current)))
