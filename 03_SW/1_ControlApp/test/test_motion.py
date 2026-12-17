"""PenSmoother and MotionRecorder, driven by a fake clock (deterministic, no waiting)."""

import json
import math

import pytest

from src.gui import recording
from src.gui.recording import MotionRecorder, MotionState
from src.gui.smoothing import MAX_TIME_CONSTANT_S, PenSmoother
from src.gui.view_model import RobotViewModel
from src.mechanics.robot import Robot

from .test_view_model import FakeLink


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def vm(qapp):
    return RobotViewModel(Robot(), FakeLink())


# ------------------------------------------------------------------ smoothing
def test_smoothing_off_moves_directly(vm, clock):
    smoother = PenSmoother(vm, clock)
    smoother.set_smoothing(0)
    smoother.drag_to((40, 140))
    assert vm.pose.end_point == (40, 140)
    assert not smoother.is_active


def test_smoothing_follows_exponentially(vm, clock):
    smoother = PenSmoother(vm, clock)
    smoother.set_smoothing(1.0)
    vm.move_pen_to((0, 140))
    smoother.drag_to((40, 140))
    assert vm.pose.end_point == (0, 140)  # nothing happens until the timer ticks

    tau = MAX_TIME_CONSTANT_S
    clock.advance(tau)  # after one time constant: 1 - 1/e ≈ 63 % of the way
    smoother._tick()
    assert vm.pose.end_point[0] == pytest.approx(40 * (1 - math.exp(-1)))

    clock.advance(20 * tau)
    smoother._tick()
    assert vm.pose.end_point == (40, 140)  # snapped onto the target once close enough
    assert not smoother.is_active


def test_smoothing_is_frame_rate_independent(qapp, clock):
    def run(steps: int) -> float:
        vm = RobotViewModel(Robot(), FakeLink())
        vm.move_pen_to((0, 140))
        smoother = PenSmoother(vm, clock)
        smoother.set_smoothing(1.0)
        smoother.drag_to((40, 140))
        for _ in range(steps):
            clock.advance(0.1 / steps)
            smoother._tick()
        return vm.pose.end_point[0]

    assert run(2) == pytest.approx(run(10))


def test_release_at_the_edge_clears_target(vm, clock):
    smoother = PenSmoother(vm, clock)
    smoother.set_smoothing(0.5)
    smoother.drag_to((25, 1000))  # far out of reach
    smoother.release()
    for _ in range(200):
        clock.advance(0.05)
        smoother._tick()
        if not smoother.is_active:
            break
    assert not smoother.is_active
    assert vm.target is None
    assert vm.is_reachable(vm.pose.end_point)


def test_smoothing_is_clamped(vm, clock):
    smoother = PenSmoother(vm, clock)
    smoother.set_smoothing(3)
    assert smoother.smoothing == 1.0
    smoother.set_smoothing(-1)
    assert smoother.smoothing == 0.0


# ------------------------------------------------------------------ recording
def record_stroke(vm, recorder, clock):
    vm.move_pen_to((0, 140))
    recorder.start_recording()
    vm.set_ink(True)
    for x in range(0, 41, 5):
        clock.advance(0.1)
        vm.move_pen_to((x, 140))
    vm.set_ink(False)
    clock.advance(0.1)
    vm.move_pen_to((40, 120))
    recorder.stop()


def test_recording_captures_poses_ink_and_time(vm, clock):
    recorder = MotionRecorder(vm, clock)
    states = []
    recorder.stateChanged.connect(states.append)
    record_stroke(vm, recorder, clock)
    samples = recorder.samples
    assert states == [MotionState.RECORDING, MotionState.IDLE]
    assert samples[0].t == 0 and (samples[0].x, samples[0].y) == (0, 140)
    assert recorder.duration == pytest.approx(1.0)
    assert [s.t for s in samples] == sorted(s.t for s in samples)
    assert any(s.ink for s in samples) and not samples[-1].ink


def test_replay_follows_timing_and_restores_ink(vm, clock):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    vm.clear_trail()
    vm.move_pen_to((30, 100))

    recorder.play()
    assert vm.pose.end_point == (0, 140)  # pen-up travel to the start
    assert recorder.state is MotionState.PLAYING
    clock.advance(0.45)
    recorder._tick()
    assert vm.pose.end_point == (15, 140)  # samples up to t = 0.4 s applied (x = 0, 5, 10, 15)
    assert vm.ink
    clock.advance(1.0)
    recorder._tick()
    assert vm.pose.end_point == (40, 120)
    assert recorder.state is MotionState.IDLE
    assert vm.ink is False
    assert vm.trail[0] == (0, 140) and (40, 140) in vm.trail


def test_replay_speed(vm, clock):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    recorder.set_speed(2.0)
    recorder.play()
    clock.advance(0.5)  # = 1.0 s of recording
    recorder._tick()
    assert recorder.state is MotionState.IDLE
    assert vm.pose.end_point == (40, 120)


def test_replay_loops(vm, clock):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    recorder.set_loop(True)
    recorder.play()
    clock.advance(1.5)
    recorder._tick()
    assert recorder.state is MotionState.PLAYING
    assert vm.pose.end_point == (0, 140)  # back at the start for the next pass
    recorder.stop()


def test_user_input_stops_playback(vm, clock):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    recorder.play()
    vm.move_pen_to((10, 100))  # e.g. the user drags the pen
    assert recorder.state is MotionState.IDLE


def test_save_and_load(vm, clock, tmp_path):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    path = tmp_path / "take.motion.json"
    recorder.save(path)
    original = recorder.samples

    other = MotionRecorder(RobotViewModel(Robot(), FakeLink()), clock)
    assert other.load(path) == []
    assert [(s.x, s.y, s.ink) for s in other.samples] == [(s.x, s.y, s.ink) for s in original]
    assert [s.t for s in other.samples] == pytest.approx([s.t for s in original])


def test_load_warns_about_other_geometry(vm, clock, tmp_path):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    path = tmp_path / "take.motion.json"
    recorder.save(path)
    data = json.loads(path.read_text())
    data["lengths"] = [80, 90, 100, 110, 50]
    path.write_text(json.dumps(data))
    warnings = recorder.load(path)
    assert warnings and "arm lengths" in warnings[0]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"format": "something else", "version": 1, "samples": []}',
        '{"format": "writing-robot-motion", "version": 99, "samples": []}',
        '{"format": "writing-robot-motion", "version": 1, "samples": [[0, 1, 2, 0]]}',
        '{"format": "writing-robot-motion", "version": 1, "samples": [[1, 1, 2, 0], [0, 1, 2, 0]]}',
        '{"format": "writing-robot-motion", "version": 1, "samples": [[0, 1], [1, 1]]}',
    ],
)
def test_load_rejects_bad_files(vm, clock, tmp_path, content):
    path = tmp_path / "bad.motion.json"
    path.write_text(content)
    recorder = MotionRecorder(vm, clock)
    with pytest.raises(ValueError):
        recorder.load(path)
    assert not recorder.has_take


def test_smoother_tick_without_target_stops(vm, clock):
    smoother = PenSmoother(vm, clock)
    smoother.set_smoothing(1.0)
    smoother.drag_to((40, 140))
    smoother.cancel()
    smoother._timer.start()  # a tick that was already queued when cancel() ran
    smoother._tick()
    assert not smoother.is_active


def test_smoother_ignores_ticks_without_elapsed_time(vm, clock):
    smoother = PenSmoother(vm, clock)
    smoother.set_smoothing(1.0)
    vm.move_pen_to((0, 140))
    smoother.drag_to((40, 140))
    smoother._tick()  # the clock has not moved
    assert vm.pose.end_point == (0, 140)
    assert smoother.is_active
    smoother.cancel()


def test_speed_must_be_positive(vm, clock):
    with pytest.raises(ValueError):
        MotionRecorder(vm, clock).set_speed(0)


def test_changing_speed_while_playing_keeps_the_position(vm, clock):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    recorder.play()
    clock.advance(0.2)  # position 0.2 s at 1x
    recorder.set_speed(2.0)
    clock.advance(0.1)  # +0.2 s at 2x
    recorder._tick()
    assert vm.pose.end_point == (15, 140)  # samples up to t = 0.4 s
    recorder.stop()


def test_recording_is_capped(vm, clock, monkeypatch):
    monkeypatch.setattr(recording, "MAX_SAMPLES", 3)
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    assert len(recorder.samples) == 3


def test_play_without_take_does_nothing(vm, clock):
    recorder = MotionRecorder(vm, clock)
    recorder.toggle_play()
    assert recorder.state is MotionState.IDLE


def test_toggle_play_stops_playback(vm, clock):
    recorder = MotionRecorder(vm, clock)
    record_stroke(vm, recorder, clock)
    recorder.toggle_play()
    assert recorder.state is MotionState.PLAYING
    recorder.toggle_play()
    assert recorder.state is MotionState.IDLE


def test_tick_when_idle_does_nothing(vm, clock):
    recorder = MotionRecorder(vm, clock)
    progress = []
    recorder.progressChanged.connect(lambda *args: progress.append(args))
    recorder._tick()
    assert progress == []
