"""RobotViewModel: the single source of truth for everything the GUI shows.

MVVM in one paragraph: the *Model* (Robot) knows the math and nothing about Qt.
The *Views* (canvas, dials, inputs) know how to draw and read input, and
nothing about the math. The *ViewModel* sits between them. Views call its
methods to request changes ("move the pen here"); it validates them against the
model, updates its state and announces the result through Qt signals. Every view
that cares listens and redraws. Views never talk to each other, so the data flows
in one direction only:

    user input → View → ViewModel method → Model → ViewModel signal → all Views
"""

import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import QObject, QTimer, Signal

from ..communication.motor_units import MotorUnits
from ..config import MotionConfig, MotorConfig
from ..logger import get_logger
from ..mechanics.robot import Point, Robot
from .motor_link import MotorLink

SEND_INTERVAL_MS: int = 20  # max. 50 frames/s on the bus, whatever the mouse does
KEEP_ALIVE_MS: int = 500  # while connected: tells the firmware the link is up (its LED pattern)
PUMP_MS: int = 20  # while points wait for room in the robot's motion queue: read replies, send more
TRAIL_MIN_STEP_MM: float = 0.25  # don't store ink points closer than this
TRAIL_MAX_POINTS: int = 50_000
CLAMP_ITERATIONS: int = 24  # bisection steps → < 1e-5 of the segment length
MAX_VELOCITY_LIMIT: int = 16000  # [steps/s] the firmware's cap (its step maths uses (4v)² in 32 bits)
ACCELERATION_LIMIT: int = 0xFF_FFFF  # [steps/s²] 24 bits in Set_motion


@dataclass(frozen=True)
class Pose:
    """Immutable snapshot of the robot, handed to the views."""

    end_point: Point
    joints: tuple[Point, Point, Point, Point, Point]  # O, A, M, B, C
    motor_angles: tuple[float, float]  # φ1, φ3 [rad]


class LinkState(Enum):
    DISCONNECTED = "Disconnected"
    CONNECTED = "Connected"
    ERROR = "Error"


class RobotViewModel(QObject):
    poseChanged = Signal(object)  # Pose
    targetChanged = Signal(object)  # Point | None: requested point the robot could not reach
    trailPointAdded = Signal(object)  # Point
    trailCleared = Signal()
    inkChanged = Signal(bool)
    linkStateChanged = Signal(object, str)  # LinkState, message
    linkChanged = Signal(str)  # name of the newly selected link
    robotInfoChanged = Signal(object)  # RobotInfo | None: what the robot answered (None = nothing to show)
    motionLimitsChanged = Signal(int, int)  # max velocity [steps/s], acceleration [steps/s²]

    def __init__(
        self,
        robot: Robot,
        link: MotorLink,
        parent: QObject | None = None,
        links: Mapping[str, MotorLink] | None = None,
        motion: MotionConfig | None = None,
        motor: MotorConfig | None = None,
    ) -> None:
        """``links``: all links the user can pick from, by name; ``link`` must be one of them.
        ``motion``: the start values of the robot's speed limits (settings.yaml → motion);
        ``motor``: gives the steps per arm turn, to show the limits in °/s."""
        super().__init__(parent)
        motion = motion or MotionConfig()
        self._motion_limits: tuple[int, int] = (round(motion.max_velocity), round(motion.acceleration))
        self.steps_per_arm_turn: float = MotorUnits(motor or MotorConfig()).steps_per_arm_rev
        self.logger: logging.Logger = get_logger()
        self.robot = robot
        self.link = link
        self._links: dict[str, MotorLink] = dict(links) if links else {link.description: link}
        names = [name for name, candidate in self._links.items() if candidate is link]
        if not names:
            raise ValueError("link must be one of links")
        self._link_name: str = names[0]
        self._pose: Pose = self._snapshot()
        self._target: Point | None = None
        self._trail: list[Point] = []
        self._ink: bool = False
        self._link_state: LinkState = LinkState.DISCONNECTED

        # Trailing throttle: remember the newest angles, send them at most every 20 ms
        self._pending_angles: tuple[float, float] | None = None
        self._send_timer = QTimer(self)
        self._send_timer.setSingleShot(True)
        self._send_timer.setInterval(SEND_INTERVAL_MS)
        self._send_timer.timeout.connect(self._flush_send)

        self._keep_alive_timer = QTimer(self)
        self._keep_alive_timer.setInterval(KEEP_ALIVE_MS)
        self._keep_alive_timer.timeout.connect(self._send_keep_alive)

        # Flow control: the robot buffers a path of points; the link holds back what doesn't fit yet
        self._pump_timer = QTimer(self)
        self._pump_timer.setInterval(PUMP_MS)
        self._pump_timer.timeout.connect(self._pump)

    # ---------------------------------------------------------------- state
    @property
    def pose(self) -> Pose:
        return self._pose

    @property
    def target(self) -> Point | None:
        return self._target

    @property
    def trail(self) -> list[Point]:
        return list(self._trail)

    @property
    def ink(self) -> bool:
        return self._ink

    @property
    def motion_limits(self) -> tuple[int, int]:
        """Max velocity [steps/s] and acceleration [steps/s²] of each motor, as set in the GUI."""
        return self._motion_limits

    @property
    def link_state(self) -> LinkState:
        return self._link_state

    @property
    def link_names(self) -> list[str]:
        return list(self._links)

    @property
    def link_name(self) -> str:
        return self._link_name

    def is_reachable(self, point: Point) -> bool:
        try:
            self.robot._solve(point)
        except ValueError:
            return False
        return True

    # -------------------------------------------------------------- actions
    def move_pen_to(self, point: Point, clamp: bool = True) -> bool:
        """Move the pen tip to point [mm].

        If point is out of reach and clamp is True, the pen goes as far as it can
        along the straight line towards it, so dragging along the edge of the
        workspace feels like sliding along a wall. Returns True if the exact
        point was reached.
        """
        point = (float(point[0]), float(point[1]))
        try:
            self.robot.set_end_point(point)
        except ValueError:
            self._set_target(point)
            if clamp:
                reachable = self._furthest_reachable(self._pose.end_point, point)
                if reachable is not None and math.dist(reachable, self._pose.end_point) > 1e-9:
                    self.robot.set_end_point(reachable)
                    self._commit_pose()
            return False
        self._set_target(None)
        self._commit_pose()
        return True

    def clear_target(self) -> None:
        """Forget the last unreachable point (e.g. when the user releases the mouse)."""
        self._set_target(None)

    def nudge(self, dx: float, dy: float) -> bool:
        x, y = self._pose.end_point
        return self.move_pen_to((x + dx, y + dy))

    def set_motor_angles(self, angle_1: float | None, angle_2: float | None) -> bool:
        """Turn the motors (radians, None = keep). Returns False if not reachable."""
        try:
            self.robot.set_motor_angles(angle_1, angle_2)
        except ValueError:
            return False
        self._set_target(None)
        self._commit_pose()
        return True

    def set_ink(self, enabled: bool) -> None:
        """Ink on = the pen draws a trail while it moves (like a pen touching paper)."""
        if enabled == self._ink:
            return
        self._ink = enabled
        self.inkChanged.emit(enabled)  # first, so views start a new stroke...
        if enabled:
            self._append_trail(self._pose.end_point)  # ...that begins at the pen

    def set_motion_limits(self, max_velocity: int, acceleration: int) -> None:
        """Change the robot's speed limits; sent at once while connected, and on every Connect.

        The firmware applies higher limits at once, also while moving. A lower acceleration waits
        until the motors have stopped (Config_motion reports it as pending).
        """
        max_velocity, acceleration = int(max_velocity), int(acceleration)
        if not 0 < max_velocity <= MAX_VELOCITY_LIMIT:
            raise ValueError(f"max velocity must be 1..{MAX_VELOCITY_LIMIT} steps/s, got {max_velocity}")
        if not 0 < acceleration <= ACCELERATION_LIMIT:
            raise ValueError(f"acceleration must be 1..{ACCELERATION_LIMIT} steps/s², got {acceleration}")
        if (max_velocity, acceleration) == self._motion_limits:
            return
        self._motion_limits = (max_velocity, acceleration)
        self.logger.info("Motion limits: %d steps/s, %d steps/s²", max_velocity, acceleration)
        self.motionLimitsChanged.emit(max_velocity, acceleration)
        if self._link_state is LinkState.CONNECTED:
            self._send_motion_limits()

    def clear_trail(self) -> None:
        self._trail.clear()
        self.trailCleared.emit()

    def connect_link(self) -> None:
        try:
            self.link.open()
        except Exception as ex:
            self.logger.error("Connecting failed: %s", ex)
            self._set_link_state(LinkState.ERROR, str(ex))
            return
        self.logger.info("Connected: %s", self.link.description)
        self._set_link_state(LinkState.CONNECTED, self.link.description)
        self._send_motion_limits()  # the GUI's limits, also after a robot reset
        self._queue_send()  # bring the robot to the pose on screen

    def disconnect_link(self) -> None:
        self._send_timer.stop()
        self._pump_timer.stop()
        self._pending_angles = None
        try:
            self.link.close()
        finally:
            self.logger.info("Disconnected: %s", self.link.description)
            self._set_link_state(LinkState.DISCONNECTED, "")

    def select_link(self, name: str) -> bool:
        """Switch to another link (CAN, UART, RTT). Refused while connected."""
        if name not in self._links:
            raise KeyError(f"unknown link {name!r}")
        if self._link_state is LinkState.CONNECTED:
            return False
        if name == self._link_name:
            return True
        if self._link_state is LinkState.ERROR:
            self.disconnect_link()  # a send error can leave the old link open; also clears the error
        self.link = self._links[name]
        self._link_name = name
        self.linkChanged.emit(name)
        return True

    # ------------------------------------------------------------- internals
    def _snapshot(self) -> Pose:
        o, a, m, b, c, _ = self.robot.get_points()
        return Pose(self.robot.get_end_point(), (o, a, m, b, c), self.robot.get_motor_angles())

    def _commit_pose(self) -> None:
        self._pose = self._snapshot()
        if self._ink:
            self._append_trail(self._pose.end_point)
        self.poseChanged.emit(self._pose)
        self._queue_send()

    def _set_target(self, point: Point | None) -> None:
        if point != self._target:
            self._target = point
            self.targetChanged.emit(point)

    def _furthest_reachable(self, start: Point, end: Point) -> Point | None:
        """Bisection on the segment start→end for the last reachable point."""
        if not self.is_reachable(start):
            return None
        low, high = 0.0, 1.0  # low is reachable, high is not
        for _ in range(CLAMP_ITERATIONS):
            mid = (low + high) / 2
            if self.is_reachable(_lerp(start, end, mid)):
                low = mid
            else:
                high = mid
        return _lerp(start, end, low)

    def _append_trail(self, point: Point) -> None:
        if self._trail and math.dist(self._trail[-1], point) < TRAIL_MIN_STEP_MM:
            return
        if len(self._trail) >= TRAIL_MAX_POINTS:
            return
        self._trail.append(point)
        self.trailPointAdded.emit(point)

    def _queue_send(self) -> None:
        if self._link_state is not LinkState.CONNECTED:
            return
        self._pending_angles = self._pose.motor_angles
        if not self._send_timer.isActive():
            self._flush_send()
            self._send_timer.start()  # anything newer waits for the timer

    def _flush_send(self) -> None:
        if self._pending_angles is None or self._link_state is not LinkState.CONNECTED:
            return
        angles, self._pending_angles = self._pending_angles, None
        try:
            self.link.send_motor_angles(*angles)
        except Exception as ex:
            self.logger.error("Sending failed: %s", ex)
            self._set_link_state(LinkState.ERROR, f"Sending failed: {ex}")
            return
        if self.link.pending_points and not self._pump_timer.isActive():
            self._pump_timer.start()

    def _pump(self) -> None:
        """Read the robot's replies; the link sends waiting points as its queue frees up."""
        try:
            info = self.link.poll()
        except Exception as ex:
            self.logger.error("Connection lost: %s", ex)
            self._set_link_state(LinkState.ERROR, f"Connection lost: {ex}")
            return
        self.robotInfoChanged.emit(info)
        if not self.link.pending_points:
            self._pump_timer.stop()

    def _send_motion_limits(self) -> None:
        try:
            self.link.set_motion_limits(*self._motion_limits)
        except Exception as ex:
            self.logger.error("Sending failed: %s", ex)
            self._set_link_state(LinkState.ERROR, f"Sending failed: {ex}")

    def _send_keep_alive(self) -> None:
        try:
            self.link.keep_alive()
            info = self.link.poll()
        except Exception as ex:
            self.logger.error("Connection lost: %s", ex)
            self._set_link_state(LinkState.ERROR, f"Connection lost: {ex}")
            return
        self.robotInfoChanged.emit(info)

    def _set_link_state(self, state: LinkState, message: str) -> None:
        if state is LinkState.CONNECTED:
            self._keep_alive_timer.start()
        else:
            self._keep_alive_timer.stop()
            self._pump_timer.stop()
        self._link_state = state
        self.linkStateChanged.emit(state, message)
        if state is not LinkState.CONNECTED:
            self.robotInfoChanged.emit(None)


def _lerp(a: Point, b: Point, t: float) -> Point:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
