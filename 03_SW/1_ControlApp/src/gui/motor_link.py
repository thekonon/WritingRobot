"""The boundary between the GUI and the hardware.

The ViewModel only knows the small MotorLink interface. Which implementation sits
behind it (real CAN, a fake for tests, the CSV protocol of P-05 later) is decided
in one place, app.py. This is the *dependency inversion* principle: high-level
code depends on an abstraction, not on python-can.
"""

import math
import socket
from typing import Any, Protocol

from ..communication import CANCommunicationHandler, Calculations, MotorUnits
from ..communication import stream_protocol as sp
from ..config import CanConfig, MotorConfig, RttConfig, SerialConfig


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

    def keep_alive(self) -> None:
        """Called every KEEP_ALIVE_MS while connected, so the robot can tell the link is up."""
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

    def keep_alive(self) -> None:
        """Nothing to do: the firmware's link LED only watches UART and RTT."""


class StreamMotorLink:
    """MotorLink over a byte stream to the STM32, bypassing CAN.

    Sends the MotorCAN.csv ``Set_motors`` message (absolute steps) wrapped in a
    stream frame (see communication/stream_protocol.py). Subclasses only open and
    close the transport.
    """

    def __init__(self, motor: MotorConfig) -> None:
        self.units = MotorUnits(motor)
        self._transport: Any = None  # anything with write(bytes) and close()

    @property
    def description(self) -> str:
        raise NotImplementedError

    @property
    def is_connected(self) -> bool:
        return self._transport is not None

    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        transport, self._transport = self._transport, None
        if transport is not None:
            transport.close()

    def send_motor_angles(self, angle_1: float, angle_2: float) -> None:
        if self._transport is None:
            raise ConnectionError("not connected")
        payload = sp.set_motors_payload(self.units.angle_to_steps(angle_1), self.units.angle_to_steps(angle_2))
        self._write(sp.encode_frame(sp.ID_SET_MOTORS, payload))

    def keep_alive(self) -> None:
        """Req_mcu with no flags: a valid frame the firmware counts (link LED) but doesn't answer."""
        if self._transport is not None:
            self._write(sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload()))

    def _write(self, frame: bytes) -> None:
        self._transport.write(frame)


class SerialMotorLink(StreamMotorLink):
    """UART straight to the STM32 (USART2) through a USB-UART adapter."""

    def __init__(self, config: SerialConfig, motor: MotorConfig) -> None:
        super().__init__(motor)
        self.config = config

    @property
    def description(self) -> str:
        return f"UART · {self.config.port} · {self.config.baudrate} Bd"

    def open(self) -> None:
        try:
            import serial  # pyserial; imported here so CAN/RTT work without it
        except ImportError as ex:
            raise ConnectionError("The serial link needs pyserial: pip install -r requirements.txt") from ex
        try:
            # serial_for_url: a normal port name, or a pyserial URL such as loop:// (tests)
            self._transport = serial.serial_for_url(
                self.config.port, baudrate=self.config.baudrate, timeout=0, write_timeout=0.5
            )
        except (serial.SerialException, ValueError) as ex:
            raise ConnectionError(
                f"Could not open {self.config.port}: {ex}. Check the adapter's port in config.yaml → serial."
            ) from ex


class _SocketWriter:
    """Gives a socket the write()/close() of a serial port."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock

    def write(self, data: bytes) -> None:
        self.sock.sendall(data)

    def close(self) -> None:
        self.sock.close()


class RttMotorLink(StreamMotorLink):
    """RTT over the ST-Link: OpenOCD serves the firmware's RTT channel 0 on a TCP port."""

    def __init__(self, config: RttConfig, motor: MotorConfig) -> None:
        super().__init__(motor)
        self.config = config

    @property
    def description(self) -> str:
        return f"RTT · ST-Link · {self.config.host}:{self.config.port}"

    def open(self) -> None:
        try:
            sock = socket.create_connection((self.config.host, self.config.port), timeout=2)
        except OSError as ex:
            raise ConnectionError(
                f"No RTT server at {self.config.host}:{self.config.port} ({ex}). Start it in the firmware "
                "folder: openocd -f openocd.cfg -f rtt_server.cfg"
            ) from ex
        sock.settimeout(1)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # small frames, send at once
        self._transport = _SocketWriter(sock)
