"""The boundary between the GUI and the hardware.

The ViewModel only knows the small MotorLink interface. Which implementation sits
behind it (real CAN, a fake for tests, the CSV protocol of P-05 later) is decided
in one place, app.py. This is the *dependency inversion* principle: high-level
code depends on an abstraction, not on python-can.
"""

import math
from typing import Protocol

from ..communication import CANCommunicationHandler, Calculations
from ..config import CanConfig


class MotorLink(Protocol):
    """Anything that can carry motor angles to the robot."""

    @property
    def description(self) -> str:
        """Short human-readable target, e.g. 'socketcan · can0 · 125 kbit/s'."""
        ...

    @property
    def is_connected(self) -> bool: ...

    def open(self) -> None:
        """Connect. Raises an exception with a user-readable message on failure."""
        ...

    def close(self) -> None: ...

    def send_motor_angles(self, angle_1: float, angle_2: float) -> None:
        """Send motor angles (φ1, φ3) in radians."""
        ...


class CanMotorLink:
    """Interim MotorLink over the ported CAN handler (ID 0, angles in degrees).

    P-05 replaces it with the MotorCAN.csv protocol (Set_motors, steps).
    """

    def __init__(self, config: CanConfig) -> None:
        self.config = config
        self._handler = CANCommunicationHandler(config, total_motors=2)

    @property
    def description(self) -> str:
        return f"{self.config.interface} · {self.config.channel} · {self.config.bitrate // 1000} kbit/s"

    @property
    def is_connected(self) -> bool:
        return self._handler.is_connected

    def open(self) -> None:
        try:
            self._handler.init_communication()
        except NotImplementedError as ex:
            raise ConnectionError(
                "SocketCAN only exists on Linux. To try the app on this PC, "
                "set can.interface: virtual in config.yaml."
            ) from ex
        except Exception as ex:  # python-can raises many types (OSError, CanError, ...)
            raise ConnectionError(f"Could not open {self.config.channel}: {ex}") from ex

    def close(self) -> None:
        self._handler.end_communication()

    def send_motor_angles(self, angle_1: float, angle_2: float) -> None:
        frame = self._handler.motor_data_frame
        frame.set_data(Calculations.map_to_data(math.degrees(angle_1)), motor=0)
        frame.set_data(Calculations.map_to_data(math.degrees(angle_2)), motor=1)
        self._handler.send_data("MotorDataFrame")
