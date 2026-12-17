"""MotionRecorder: record what the pen does, replay it later, save it to a file.

Recording listens to the ViewModel's signals, so it captures every pose no matter
where it came from: dragging, dials, typed values or keyboard nudges. Each sample
also stores whether ink was on, so a replay redraws the same strokes.

Replaying feeds the samples back through the same ViewModel method the mouse
uses (move_pen_to). Canvas, dials, status bar and the CAN link all follow
automatically: the replay drives the real robot too. If any other source moves
the pen during playback, the user has taken over and playback stops.
"""

import json
import math
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from .view_model import Pose, RobotViewModel

FILE_FORMAT_VERSION: int = 1
TICK_MS: int = 16
MAX_SAMPLES: int = 200_000  # ~55 min at 60 poses/s
SPEEDS: tuple[float, ...] = (0.5, 1.0, 2.0, 4.0)


@dataclass(frozen=True)
class Sample:
    t: float  # seconds since the start of the recording
    x: float
    y: float
    ink: bool


class MotionState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PLAYING = "playing"


class MotionRecorder(QObject):
    stateChanged = Signal(object)  # MotionState
    takeChanged = Signal()  # the recorded samples changed (new recording, load, clear)
    progressChanged = Signal(float, float)  # position [s], duration [s]
    optionsChanged = Signal()  # speed or loop

    def __init__(
        self,
        view_model: RobotViewModel,
        clock: Callable[[], float] = time.perf_counter,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.vm = view_model
        self._clock = clock
        self._samples: list[Sample] = []
        self._state = MotionState.IDLE
        self._t0: float = 0.0
        self._index: int = 0
        self._applying = False  # True while playback itself moves the pen
        self._ink_before_play = False
        self.speed: float = 1.0
        self.loop: bool = False

        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        view_model.poseChanged.connect(self._on_pose)
        view_model.inkChanged.connect(self._on_ink)

    # --------------------------------------------------------------- state
    @property
    def state(self) -> MotionState:
        return self._state

    @property
    def samples(self) -> tuple[Sample, ...]:
        return tuple(self._samples)

    @property
    def duration(self) -> float:
        return self._samples[-1].t if self._samples else 0.0

    @property
    def has_take(self) -> bool:
        return len(self._samples) >= 2

    def set_speed(self, speed: float) -> None:
        if speed <= 0:
            raise ValueError("speed must be positive")
        if self._state is MotionState.PLAYING:
            # keep the current playback position when the speed changes
            position = (self._clock() - self._t0) * self.speed
            self._t0 = self._clock() - position / speed
        self.speed = speed
        self.optionsChanged.emit()

    def set_loop(self, loop: bool) -> None:
        self.loop = loop
        self.optionsChanged.emit()

    # ------------------------------------------------------------- record
    def start_recording(self) -> None:
        self.stop()
        self._samples = []
        self._t0 = self._clock()
        self._add_sample(self.vm.pose)
        self._set_state(MotionState.RECORDING)
        self._timer.start()  # only to update the elapsed-time display

    def toggle_recording(self) -> None:
        if self._state is MotionState.RECORDING:
            self.stop()
        else:
            self.start_recording()

    def _on_pose(self, pose: Pose) -> None:
        if self._state is MotionState.RECORDING:
            self._add_sample(pose)
        elif self._state is MotionState.PLAYING and not self._applying:
            self.stop()  # someone else moved the pen: the user takes over

    def _on_ink(self, _enabled: bool) -> None:
        if self._state is MotionState.RECORDING:
            self._add_sample(self.vm.pose)  # exact pen-up / pen-down moment

    def _add_sample(self, pose: Pose) -> None:
        if len(self._samples) >= MAX_SAMPLES:
            return
        x, y = pose.end_point
        self._samples.append(Sample(self._clock() - self._t0, x, y, self.vm.ink))

    # --------------------------------------------------------------- play
    def play(self) -> None:
        if not self.has_take:
            return
        self.stop()
        self._ink_before_play = self.vm.ink
        self._start_pass()
        self._set_state(MotionState.PLAYING)
        self._timer.start()

    def toggle_play(self) -> None:
        if self._state is MotionState.PLAYING:
            self.stop()
        else:
            self.play()

    def _start_pass(self) -> None:
        """Travel with the pen up to the first sample, then restart the clock."""
        first = self._samples[0]
        with self._driving():
            self.vm.set_ink(False)
            self.vm.move_pen_to((first.x, first.y))
            self.vm.set_ink(first.ink)
        self._index = 1
        self._t0 = self._clock()

    def _tick(self) -> None:
        elapsed = self._clock() - self._t0
        if self._state is MotionState.RECORDING:
            self.progressChanged.emit(elapsed, elapsed)
            return
        if self._state is not MotionState.PLAYING:
            return
        position = elapsed * self.speed
        with self._driving():
            while self._index < len(self._samples) and self._samples[self._index].t <= position:
                sample = self._samples[self._index]
                if sample.ink != self.vm.ink:
                    self.vm.set_ink(sample.ink)
                self.vm.move_pen_to((sample.x, sample.y))
                self._index += 1
        self.progressChanged.emit(min(position, self.duration), self.duration)
        if self._index >= len(self._samples):
            if self.loop:
                self._start_pass()
            else:
                self.stop()

    # --------------------------------------------------------------- stop
    def stop(self) -> None:
        state = self._state
        if state is MotionState.IDLE:
            return
        self._timer.stop()
        self._set_state(MotionState.IDLE)
        if state is MotionState.RECORDING:
            self.takeChanged.emit()
            self.progressChanged.emit(self.duration, self.duration)
        elif state is MotionState.PLAYING:
            self.vm.set_ink(self._ink_before_play)
            self.progressChanged.emit(0.0, self.duration)

    def clear(self) -> None:
        self.stop()
        self._samples = []
        self.takeChanged.emit()
        self.progressChanged.emit(0.0, 0.0)

    # --------------------------------------------------------------- files
    def save(self, path: Path | str) -> None:
        data = {
            "format": "writing-robot-motion",
            "version": FILE_FORMAT_VERSION,
            "created": datetime.now().isoformat(timespec="seconds"),
            "lengths": list(self.vm.robot.lengths),
            "samples": [[round(s.t, 4), round(s.x, 4), round(s.y, 4), int(s.ink)] for s in self._samples],
        }
        Path(path).write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")

    def load(self, path: Path | str) -> list[str]:
        """Load a recording; returns warnings (e.g. other arm lengths). Raises ValueError if invalid."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if data.get("format") != "writing-robot-motion":
                raise ValueError("not a Writing Robot motion file")
            if data.get("version") != FILE_FORMAT_VERSION:
                raise ValueError(f"unsupported version {data.get('version')}")
            samples = [Sample(float(t), float(x), float(y), bool(ink)) for t, x, y, ink in data["samples"]]
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as ex:
            raise ValueError(f"cannot read {Path(path).name}: {ex}") from ex
        if len(samples) < 2:
            raise ValueError("the recording is empty")
        if any(b.t < a.t for a, b in zip(samples, samples[1:])) or not all(
            math.isfinite(v) for s in samples for v in (s.t, s.x, s.y)
        ):
            raise ValueError("samples must be finite and in time order")

        warnings = []
        lengths = data.get("lengths")
        if lengths and tuple(float(v) for v in lengths) != tuple(self.vm.robot.lengths):
            warnings.append(f"recorded with arm lengths {lengths}; points out of reach will be clamped")
        self.stop()
        self._samples = samples
        self.takeChanged.emit()
        self.progressChanged.emit(0.0, self.duration)
        return warnings

    # ------------------------------------------------------------ helpers
    def _set_state(self, state: MotionState) -> None:
        self._state = state
        self.stateChanged.emit(state)

    @contextmanager
    def _driving(self) -> Iterator[None]:
        """Pose changes inside this block come from playback, not from the user."""
        self._applying = True
        try:
            yield
        finally:
            self._applying = False
