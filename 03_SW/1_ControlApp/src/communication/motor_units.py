"""Motor angle ↔ step conversion from config.motor (part of P-05)."""

import math

from ..config import MotorConfig


class MotorUnits:
    """Steps of the motor *shaft* per revolution of the *arm*: steps/rev × microstepping × gear ratio.

    Step 0 is angle 0, i.e. the arm along +X (there is no homing yet, Q3).
    """

    def __init__(self, config: MotorConfig) -> None:
        self.steps_per_arm_rev: float = config.steps_per_rev * config.microstepping * config.gear_ratio

    def angle_to_steps(self, angle: float) -> int:
        """Arm angle [rad] → absolute target step (rounded to the nearest step)."""
        return round(angle / (2 * math.pi) * self.steps_per_arm_rev)

    def steps_to_angle(self, steps: int) -> float:
        return steps / self.steps_per_arm_rev * 2 * math.pi
