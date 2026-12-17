"""PenSmoother: lets the pen follow the mouse with a smooth, jitter-free lag.

The canvas no longer moves the pen straight to the mouse. It sets a *target*
and the smoother walks the pen towards it on a 60 Hz timer, using exponential
smoothing (a first-order low-pass filter):

    pen += (target - pen) * (1 - exp(-dt / tau))

tau (the time constant) comes from the "Smoothing" slider: 0 = off (direct),
100 % = MAX_TIME_CONSTANT_S. Because alpha is computed from the real elapsed
time dt, the motion looks the same whether a frame takes 10 ms or 40 ms.
Hand jitter (fast, small wiggles) is filtered out; slow, deliberate strokes pass.
"""

import math
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from ..mechanics.robot import Point
from .view_model import RobotViewModel

MAX_TIME_CONSTANT_S: float = 0.25
TICK_MS: int = 16  # ~60 Hz
SETTLE_DISTANCE_MM: float = 0.01


class PenSmoother(QObject):
    smoothingChanged = Signal(float)  # 0..1

    def __init__(
        self,
        view_model: RobotViewModel,
        clock: Callable[[], float] = time.perf_counter,  # monotonic() ticks in ~16 ms steps on Windows
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.vm = view_model
        self._clock = clock
        self._smoothing: float = 0.0
        self._target: Point | None = None
        self._released = True
        self._last_tick: float = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------ settings
    @property
    def smoothing(self) -> float:
        return self._smoothing

    def set_smoothing(self, amount: float) -> None:
        """0 = off (the pen sticks to the mouse), 1 = maximum smoothing."""
        amount = min(1.0, max(0.0, float(amount)))
        if amount != self._smoothing:
            self._smoothing = amount
            self.smoothingChanged.emit(amount)

    @property
    def time_constant(self) -> float:
        return self._smoothing * MAX_TIME_CONSTANT_S

    @property
    def is_active(self) -> bool:
        return self._timer.isActive()

    @property
    def target(self) -> Point | None:
        """Where the pen is heading while it lags behind the mouse."""
        return self._target if self._timer.isActive() else None

    # --------------------------------------------------------------- input
    def drag_to(self, point: Point) -> None:
        """New mouse target while dragging."""
        self._released = False
        if self.time_constant <= 0:
            self._timer.stop()
            self.vm.move_pen_to(point)
            return
        self._target = point
        if not self._timer.isActive():
            self._last_tick = self._clock()
            self._timer.start()

    def release(self) -> None:
        """Mouse let go: the pen still glides to the last target, then stops."""
        self._released = True
        if not self._timer.isActive():
            self.vm.clear_target()

    def cancel(self) -> None:
        """Stop immediately where the pen is (e.g. before a replay or a nudge)."""
        self._timer.stop()
        self._target = None
        self._released = True

    # -------------------------------------------------------------- engine
    def _tick(self) -> None:
        if self._target is None:
            self._timer.stop()
            return
        now = self._clock()
        dt = now - self._last_tick
        if dt <= 0:
            return  # no time has passed: nothing to do (and nothing to conclude)
        self._last_tick = now
        tau = self.time_constant
        alpha = 1.0 if tau <= 0 else 1.0 - math.exp(-dt / tau)

        x, y = self.vm.pose.end_point
        tx, ty = self._target
        step = (x + (tx - x) * alpha, y + (ty - y) * alpha)
        if math.dist(step, self._target) < SETTLE_DISTANCE_MM:
            step = self._target
        exact = self.vm.move_pen_to(step)
        reached = exact and step == self._target
        # pinned at the workspace edge: the step was out of reach and the pen could not advance
        stuck = not exact and math.dist(self.vm.pose.end_point, (x, y)) < 1e-6
        if reached or (stuck and self._released):
            self._timer.stop()
            self._target = None
            if self._released:
                self.vm.clear_target()
