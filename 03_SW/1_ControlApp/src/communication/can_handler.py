"""CAN bus handler, ported from the legacy gui/control/_tools.py.

Interim implementation: it sends MotorDataFrame (ID 0, degree encoding).
Proposal P-05 replaces it with the MotorCAN.csv protocol.
"""

import logging
import os

import can

from ..config import CanConfig
from ..logger import get_logger


class MotorDataFrame:
    """CAN frame with 4 data bytes per motor: motor 0 → bytes 0-3, motor 1 → bytes 4-7."""

    BYTES_PER_MOTOR: int = 4

    def __init__(self, total_motors: int = 1, msg_id: int = 0) -> None:
        if total_motors not in (1, 2):
            raise ValueError("MotorDataFrame supports 1 or 2 motors")
        self.total_motors: int = total_motors
        self.MSG_ID: int = msg_id
        self.data: list[int] = [0] * (self.BYTES_PER_MOTOR * total_motors)
        self._create_msg()

    def set_data(self, data: list[int], motor: int = 0) -> None:
        if not 0 <= motor < self.total_motors:
            raise ValueError(f"Motor index {motor} out of range (total {self.total_motors})")
        if len(data) != self.BYTES_PER_MOTOR:
            raise ValueError(f"Motor data must be {self.BYTES_PER_MOTOR} bytes, got {len(data)}")
        start = motor * self.BYTES_PER_MOTOR
        self.data[start : start + self.BYTES_PER_MOTOR] = data
        self._create_msg()

    def get_msg(self) -> can.Message:
        return self._msg

    def _create_msg(self) -> None:
        self._msg: can.Message = can.Message(
            arbitration_id=self.MSG_ID, is_extended_id=False, data=self.data
        )


class CANCommunicationHandler:
    """
    1) Create this object
    2) init_communication()
    3) Modify data: obj.motor_data_frame.set_data(data, motor)
    4) send_data("MotorDataFrame")
    """

    def __init__(self, config: CanConfig | None = None, total_motors: int = 2) -> None:
        self.logger: logging.Logger = get_logger()
        self.config: CanConfig = config or CanConfig()
        self.bus: can.BusABC | None = None
        self.motor_data_frame: MotorDataFrame = MotorDataFrame(total_motors=total_motors)

    @property
    def is_connected(self) -> bool:
        return self.bus is not None

    def send_data(self, selected_type: str) -> None:
        """Send the selected frame via CAN"""
        if self.bus is None:
            raise ValueError("Initialization needs to be done")
        frames = {"MotorDataFrame": self.motor_data_frame}
        frame = frames.get(selected_type)
        if frame is None:
            raise ValueError(f"Unknown message type: {selected_type}")
        self.logger.debug("Sending %s", selected_type)
        self.bus.send(frame.get_msg())

    def init_communication(self) -> None:
        if self.config.interface == "socketcan":
            if os.name == "nt":
                raise NotImplementedError("socketcan is Linux only, run it on the Raspberry Pi")
            # TODO(P-05): move interface setup out of the app
            os.system(
                f"sudo ip link set {self.config.channel} up type can bitrate {self.config.bitrate}"
            )
        self.bus = can.interface.Bus(
            channel=self.config.channel, interface=self.config.interface, bitrate=self.config.bitrate
        )

    def end_communication(self) -> None:
        if self.bus is None:
            return
        self.bus.shutdown()
        self.bus = None
        if self.config.interface == "socketcan":
            os.system(f"sudo ip link set {self.config.channel} down")
