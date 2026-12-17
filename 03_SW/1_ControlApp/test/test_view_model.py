import math

import pytest
from PySide6.QtTest import QTest

from src.gui import view_model
from src.gui.view_model import LinkState, RobotViewModel
from src.mechanics.robot import Robot


class FakeLink:
    """Records what would go over the bus."""

    description = "fake"
    pending_points = 0  # everything sent at once

    def __init__(self, fail_open: bool = False) -> None:
        self.fail_open = fail_open
        self.is_connected = False
        self.sent: list[tuple[float, float]] = []
        self.pings = 0
        self.limits: list[tuple[int, int]] = []
        self.fail_limits = False

    def open(self) -> None:
        if self.fail_open:
            raise ConnectionError("no bus here")
        self.is_connected = True

    def close(self) -> None:
        self.is_connected = False

    def send_motor_angles(self, angle_1: float, angle_2: float) -> None:
        self.sent.append((angle_1, angle_2))

    def keep_alive(self) -> None:
        self.pings += 1

    def set_motion_limits(self, max_velocity: int, acceleration: int) -> None:
        if self.fail_limits:
            raise OSError("cable pulled")
        self.limits.append((max_velocity, acceleration))

    def poll(self):
        return None


@pytest.fixture
def vm(qapp):
    return RobotViewModel(Robot(), FakeLink())


def collect(signal):
    received = []
    signal.connect(lambda *args: received.append(args[0] if len(args) == 1 else args))
    return received


def test_move_pen_emits_pose(vm):
    poses = collect(vm.poseChanged)
    assert vm.move_pen_to((40, 140))
    assert vm.pose.end_point == (40, 140)
    assert poses[-1] is vm.pose
    assert vm.target is None


def test_unreachable_point_is_clamped_to_the_boundary(vm):
    start = vm.pose.end_point
    targets = collect(vm.targetChanged)
    assert not vm.move_pen_to((25, 1000))
    x, y = vm.pose.end_point
    assert y > start[1]  # moved towards the target...
    assert vm.is_reachable((x, y))  # ...stayed reachable...
    assert not vm.is_reachable((x, y + 0.01))  # ...and stopped right at the edge
    assert targets[-1] == (25, 1000)
    vm.clear_target()
    assert vm.target is None


def test_unreachable_point_without_clamp_keeps_pose(vm):
    start = vm.pose
    assert not vm.move_pen_to((25, 1000), clamp=False)
    assert vm.pose == start


def test_set_motor_angles_roundtrip(vm):
    vm.move_pen_to((60, 120))
    angles = vm.pose.motor_angles
    vm.move_pen_to((0, 150))
    assert vm.set_motor_angles(*angles)
    assert vm.pose.end_point == pytest.approx((60, 120))


def test_set_motor_angles_rejected(vm):
    start = vm.pose
    assert not vm.set_motor_angles(0.5, 0.5)
    assert vm.pose == start


def test_ink_trail(vm):
    added = collect(vm.trailPointAdded)
    vm.move_pen_to((30, 140))  # ink off: nothing recorded
    assert vm.trail == []
    vm.set_ink(True)
    for x in range(30, 41):
        vm.move_pen_to((x, 140))
    vm.move_pen_to((40.1, 140))  # closer than the minimum step: skipped
    assert len(vm.trail) == 11
    assert added == vm.trail
    vm.clear_trail()
    assert vm.trail == []


def test_nudge(vm):
    vm.move_pen_to((30, 140))
    vm.nudge(1.5, -2)
    assert vm.pose.end_point == pytest.approx((31.5, 138))


def test_connect_failure_reports_error(qapp):
    vm = RobotViewModel(Robot(), FakeLink(fail_open=True))
    states = collect(vm.linkStateChanged)
    vm.connect_link()
    assert vm.link_state is LinkState.ERROR
    assert states[-1] == (LinkState.ERROR, "no bus here")


def test_sending_is_throttled_and_sends_latest(vm):
    link = vm.link
    vm.connect_link()
    assert vm.link_state is LinkState.CONNECTED
    assert len(link.sent) == 1  # current pose is sent on connect
    for x in range(20, 40):
        vm.move_pen_to((x, 140))  # 20 poses within a few microseconds
    assert len(link.sent) == 1  # held back by the 20 ms throttle
    QTest.qWait(60)
    assert len(link.sent) == 2  # ...then only the newest one goes out
    assert link.sent[-1] == pytest.approx(vm.pose.motor_angles)
    vm.disconnect_link()
    vm.move_pen_to((10, 140))
    QTest.qWait(40)
    assert len(link.sent) == 2


def test_angles_in_pose_are_radians(vm):
    vm.move_pen_to((25, 150))
    assert all(0 <= a < math.tau for a in vm.pose.motor_angles)


def test_throttle_timer_without_new_pose_sends_nothing(vm):
    vm.connect_link()
    QTest.qWait(40)  # the throttle timer fires with nothing pending
    assert len(vm.link.sent) == 1


def test_send_error_is_reported(vm):
    def broken(*_angles):
        raise OSError("bus off")

    vm.link.send_motor_angles = broken
    states = collect(vm.linkStateChanged)
    vm.connect_link()
    assert vm.link_state is LinkState.ERROR
    assert states[-1] == (LinkState.ERROR, "Sending failed: bus off")


def test_motion_limits_start_from_the_settings_and_go_out_on_connect(qapp):
    from src.config import MotionConfig, MotorConfig

    vm = RobotViewModel(Robot(), FakeLink(), motion=MotionConfig(max_velocity=2500.4, acceleration=9000),
                        motor=MotorConfig(gear_ratio=3))
    assert vm.motion_limits == (2500, 9000)
    assert vm.steps_per_arm_turn == 9600
    vm.set_motion_limits(2000, 8000)  # disconnected: only remembered
    assert vm.link.limits == []
    vm.connect_link()
    assert vm.link.limits == [(2000, 8000)]  # also after a robot reset, before the first point
    assert RobotViewModel(Robot(), FakeLink()).steps_per_arm_turn == 12000  # defaults: settings.yaml


def test_motion_limits_change_while_connected(vm):
    changes = collect(vm.motionLimitsChanged)
    vm.connect_link()
    vm.set_motion_limits(4000, 30000)
    vm.set_motion_limits(4000, 30000)  # same again: nothing to send
    assert vm.link.limits[-1] == (4000, 30000) and len(vm.link.limits) == 2
    assert changes == [(4000, 30000)]


@pytest.mark.parametrize("limits", [(0, 1000), (16001, 1000), (1000, 0), (1000, 0x100_0000)])
def test_motion_limits_out_of_range_are_refused(vm, limits):
    with pytest.raises(ValueError):
        vm.set_motion_limits(*limits)
    assert vm.motion_limits == (3000, 20000)


def test_motion_limits_send_error_is_reported(vm):
    vm.connect_link()
    vm.link.fail_limits = True
    vm.set_motion_limits(1000, 1000)
    assert vm.link_state is LinkState.ERROR


def test_keep_alive_only_while_connected(vm):
    vm._keep_alive_timer.setInterval(10)
    QTest.qWait(40)
    assert vm.link.pings == 0  # not connected
    vm.connect_link()
    QTest.qWait(60)
    assert vm.link.pings >= 2
    vm.disconnect_link()
    pings = vm.link.pings
    QTest.qWait(40)
    assert vm.link.pings == pings


def test_keep_alive_failure_reports_lost_connection(vm):
    def broken():
        raise OSError("port gone")

    vm._keep_alive_timer.setInterval(10)
    vm.link.keep_alive = broken
    vm.connect_link()
    QTest.qWait(40)
    assert vm.link_state is LinkState.ERROR
    assert not vm._keep_alive_timer.isActive()


def two_link_vm():
    first, second = FakeLink(), FakeLink()
    vm = RobotViewModel(Robot(), first, links={"CAN": first, "UART": second})
    return vm, first, second


def test_single_link_is_listed_by_description(vm):
    assert vm.link_names == ["fake"]
    assert vm.link_name == "fake"


def test_link_must_be_one_of_links(qapp):
    with pytest.raises(ValueError):
        RobotViewModel(Robot(), FakeLink(), links={"CAN": FakeLink()})


def test_select_link_switches_while_disconnected(qapp):
    vm, first, second = two_link_vm()
    changed = collect(vm.linkChanged)
    assert vm.link_names == ["CAN", "UART"]
    assert vm.select_link("UART")
    assert vm.link is second and vm.link_name == "UART" and changed == ["UART"]
    assert vm.select_link("UART") and changed == ["UART"]  # same link: no signal
    vm.connect_link()
    assert second.sent and not first.sent


def test_select_link_refused_while_connected(qapp):
    vm, first, _ = two_link_vm()
    vm.connect_link()
    assert not vm.select_link("UART")
    assert vm.link is first
    with pytest.raises(KeyError):
        vm.select_link("USB")


def test_select_link_after_error_closes_the_old_link(qapp):
    vm, first, second = two_link_vm()

    def broken(*_angles):
        raise OSError("cable pulled")

    first.send_motor_angles = broken
    vm.connect_link()  # opens, then the first send fails
    assert vm.link_state is LinkState.ERROR and first.is_connected
    assert vm.select_link("UART")
    assert not first.is_connected
    assert vm.link_state is LinkState.DISCONNECTED


def test_ink_trail_is_capped(vm, monkeypatch):
    monkeypatch.setattr(view_model, "TRAIL_MAX_POINTS", 3)
    vm.set_ink(True)
    for x in range(20, 40):
        vm.move_pen_to((x, 140))
    assert len(vm.trail) == 3


def test_clamping_needs_a_reachable_start(vm):
    assert vm._furthest_reachable((500, 500), (25, 150)) is None


def test_robot_info_is_polled_while_connected_and_cleared_after(vm):
    info = object()
    vm.link.poll = lambda: info
    received = collect(vm.robotInfoChanged)
    vm._keep_alive_timer.setInterval(10)
    vm.connect_link()
    QTest.qWait(40)
    assert received and received[-1] is info
    vm.disconnect_link()
    assert received[-1] is None


def test_failing_poll_reports_lost_connection(vm):
    def broken():
        raise ConnectionError("the RTT server closed the connection")

    vm.link.poll = broken
    vm._keep_alive_timer.setInterval(10)
    vm.connect_link()
    QTest.qWait(40)
    assert vm.link_state is LinkState.ERROR


class QueueingLink(FakeLink):
    """Like a stream link whose robot queue is full: points wait until poll() finds room."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting: list[tuple[float, float]] = []
        self.room = 0
        self.polls = 0

    @property
    def pending_points(self) -> int:
        return len(self.waiting)

    def send_motor_angles(self, angle_1: float, angle_2: float) -> None:
        self.waiting.append((angle_1, angle_2))

    def poll(self):
        self.polls += 1
        while self.waiting and self.room:
            self.sent.append(self.waiting.pop(0))
            self.room -= 1
        return f"poll {self.polls}"


def test_waiting_points_are_pumped_out_as_the_robot_makes_room(qapp):
    link = QueueingLink()
    vm = RobotViewModel(Robot(), link)
    infos = collect(vm.robotInfoChanged)
    vm.connect_link()  # sends the pose on screen: it waits for room
    assert link.pending_points == 1
    assert vm._pump_timer.isActive()
    QTest.qWait(60)
    assert link.polls >= 2 and link.sent == []  # still full: keeps asking
    link.room = 5
    QTest.qWait(60)
    assert link.sent and link.pending_points == 0
    assert not vm._pump_timer.isActive()  # nothing waits: stop pumping
    assert infos and infos[-1].startswith("poll")


def test_failing_pump_reports_lost_connection(qapp):
    link = QueueingLink()
    vm = RobotViewModel(Robot(), link)
    vm.connect_link()

    def broken():
        raise ConnectionError("cable pulled")

    link.poll = broken
    QTest.qWait(60)
    assert vm.link_state is LinkState.ERROR
    assert not vm._pump_timer.isActive()


def test_disconnect_stops_the_pump(qapp):
    link = QueueingLink()
    vm = RobotViewModel(Robot(), link)
    vm.connect_link()
    assert vm._pump_timer.isActive()
    vm.disconnect_link()
    assert not vm._pump_timer.isActive()
