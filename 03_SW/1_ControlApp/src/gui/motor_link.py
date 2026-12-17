"""The boundary between the GUI and the hardware.

The ViewModel only knows the small MotorLink interface. Which implementation sits
behind it (real CAN, a fake for tests, the CSV protocol of P-05 later) is decided
in one place, app.py. This is the *dependency inversion* principle: high-level
code depends on an abstraction, not on python-can.
"""

import glob
from collections import deque
import math
import os
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ..communication import CANCommunicationHandler, Calculations, MotorUnits
from ..communication import stream_protocol as sp
from ..config import DEFAULT_CONFIG_PATH, CanConfig, MotorConfig, RttConfig, SerialConfig
from ..logger import get_logger, log_dir


@dataclass(frozen=True)
class RobotInfo:
    """What the robot has told us so far (shown in the Connection card)."""

    frames_sent: int = 0
    frames_received: int = 0
    firmware: tuple[int, int] | None = None  # Config_firmware (major, minor)
    steps: tuple[int, int] | None = None  # Config_cur_step (left, right), 14 bits
    microstepping: tuple[int, int] | None = None  # Config_steps, log2 of the divisor
    seconds_since_reply: float | None = None  # None = no reply yet
    queue_free: int | None = None  # Status_queue: Set_motors the robot's motion queue can take now
    queue_size: int | None = None  # Status_queue: capacity of that queue
    moving: bool | None = None  # Status_queue: the motors are running
    pending: int = 0  # points waiting in the app for room in the robot's queue
    motion: tuple[int, int] | None = None  # Config_motion: max velocity [steps/s], acceleration [steps/s²]
    motion_pending: bool = False  # Config_motion: new limits wait until the motors stop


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

    def set_motion_limits(self, max_velocity: int, acceleration: int) -> None:
        """Set the robot's max velocity [steps/s] and acceleration [steps/s²] (per motor)."""
        ...

    def poll(self) -> RobotInfo | None:
        """Read what the robot sent and send what it has room for. None if this link can't receive (yet)."""
        ...

    @property
    def pending_points(self) -> int:
        """Points waiting in the app for room in the robot's queue (0 = everything is sent)."""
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
                "set can.interface: virtual in 0_Settings/settings.yaml."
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

    def set_motion_limits(self, max_velocity: int, acceleration: int) -> None:
        """Not in the interim CAN format: the robot keeps its limits (P-05)."""

    def poll(self) -> RobotInfo | None:
        return None  # receiving over CAN comes with P-05

    @property
    def pending_points(self) -> int:
        return 0  # sent at once: no flow control on the interim CAN link


MAX_PENDING_POINTS: int = 20_000  # points the app holds back while the robot's queue is full
STATUS_RETRY_S: float = 0.2  # ask for Status_queue again if the answer got lost
COUNTER_MASK: int = 0xFFFF  # Status_queue.received is 16 bits


class StreamMotorLink:
    """MotorLink over a byte stream to the STM32, bypassing CAN.

    Sends the MotorCAN.csv messages wrapped in stream frames (communication/stream_protocol.py):
    ``Set_motors`` in absolute steps, and ``Req_mcu`` to make the robot answer. On connect it
    asks for everything (firmware version, microstepping, lengths, steps, queue); every keep-alive
    asks for the step counters, so poll() shows a live, two-way link. Subclasses open the transport.

    Flow control: the firmware buffers ``Set_motors`` in a motion queue (look-ahead, smooth
    motion) and answers every one with ``Status_queue``. Points wait here in order until the
    robot has room for them; poll() sends them and asks for ``Status_queue`` while waiting.
    """

    def __init__(self, motor: MotorConfig) -> None:
        self.units = MotorUnits(motor)
        self.logger = get_logger()
        self._transport: Any = None  # write(bytes), read_available() -> bytes, close()
        self._decoder = sp.FrameDecoder()
        self._outbox: deque[tuple[int, int]] = deque()
        self._reset_info()

    def _reset_info(self) -> None:
        self._sent = 0
        self._received = 0
        self._firmware: tuple[int, int] | None = None
        self._steps: tuple[int, int] | None = None
        self._microstepping: tuple[int, int] | None = None
        self._last_reply: float | None = None
        self._queue: sp.QueueStatus | None = None
        self._motors_sent = 0  # Set_motors sent, mod 65536 (compared with QueueStatus.received)
        self._status_asked: float | None = None  # when we last asked for Status_queue
        self._last_queued: tuple[int, int] | None = None
        self._overflow_logged = False
        self._motion: sp.MotionStatus | None = None
        self._outbox.clear()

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

    @property
    def pending_points(self) -> int:
        return len(self._outbox)

    def send_motor_angles(self, angle_1: float, angle_2: float) -> None:
        """Queue a point of the path; it goes out as soon as the robot has room (see poll())."""
        if self._transport is None:
            raise ConnectionError("not connected")
        steps = (self.units.angle_to_steps(angle_1), self.units.angle_to_steps(angle_2))
        if steps == self._last_queued:
            return  # same step targets: nothing to move, don't use up a queue slot
        if len(self._outbox) >= MAX_PENDING_POINTS:
            if not self._overflow_logged:
                self.logger.warning("Robot too slow: %d points waiting, dropping new ones", len(self._outbox))
                self._overflow_logged = True
            return
        self._outbox.append(steps)
        self._last_queued = steps
        self._send_queued()

    def room(self) -> int:
        """Set_motors the robot can take now: free slots minus what is still on its way."""
        if self._queue is None:
            return 0  # wait for the first Status_queue
        in_flight = (self._motors_sent - self._queue.received) & COUNTER_MASK
        return max(0, self._queue.free_slots - in_flight)

    def keep_alive(self) -> None:
        """Ask for steps, queue and limits: the firmware's LED shows the link, the replies prove it works."""
        if self._transport is not None:
            self._write(sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(cur_steps=True, queue=True, motion=True)))

    def set_motion_limits(self, max_velocity: int, acceleration: int) -> None:
        """Sent at once, outside the point queue; the robot answers with Config_motion."""
        if self._transport is None:
            raise ConnectionError("not connected")
        self._write(sp.encode_frame(sp.ID_SET_MOTION, sp.set_motion_payload(max_velocity, acceleration)))

    def poll(self) -> RobotInfo | None:
        if self._transport is not None:
            for frame in self._decoder.feed(self._transport.read_available()):
                self._handle(frame)
            self._send_queued()
        age = None if self._last_reply is None else time.monotonic() - self._last_reply
        queue = self._queue
        return RobotInfo(
            self._sent, self._received, self._firmware, self._steps, self._microstepping, age,
            queue_free=None if queue is None else self.room(),
            queue_size=None if queue is None else queue.queue_size,
            moving=None if queue is None else queue.moving,
            pending=len(self._outbox),
            motion=None if self._motion is None else (self._motion.max_velocity, self._motion.acceleration),
            motion_pending=self._motion is not None and self._motion.pending,
        )

    # --------------------------------------------------------------- internals
    def _connected(self, transport: Any) -> None:
        """Subclasses call this once the transport is open."""
        self._transport = transport
        self._decoder = sp.FrameDecoder()
        self._reset_info()
        # Ask for everything once: the firmware version proves the robot answers, the queue
        # status lets the first Set_motors go
        self._write(sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(True, True, True, True, True, True)))
        self._status_asked = time.monotonic()

    def _send_queued(self) -> None:
        """Send waiting points while the robot has room; otherwise ask how much room it has."""
        room = self.room()
        while self._outbox and room > 0:
            left, right = self._outbox.popleft()
            self._write(sp.encode_frame(sp.ID_SET_MOTORS, sp.set_motors_payload(left, right)))
            self._motors_sent = (self._motors_sent + 1) & COUNTER_MASK
            room -= 1
        if self._outbox:
            now = time.monotonic()
            if self._status_asked is None or now - self._status_asked >= STATUS_RETRY_S:
                self._write(sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(queue=True)))
                self._status_asked = now
        else:
            self._overflow_logged = False

    def _write(self, frame: bytes) -> None:
        self._transport.write(frame)
        self._sent += 1

    def _handle(self, frame: sp.Frame) -> None:
        if frame.msg_id < sp.ID_CONFIG_STEPS:
            return  # not from the MCU (e.g. our own frames echoed back)
        self._received += 1
        self._last_reply = time.monotonic()
        data = frame.payload
        if frame.msg_id == sp.ID_CONFIG_FIRMWARE:
            firmware = (sp.get_signal(data, 0, 8), sp.get_signal(data, 8, 8))
            if firmware != self._firmware:
                self.logger.info("Robot firmware %d.%d answers on %s", *firmware, self.description)
            self._firmware = firmware
        elif frame.msg_id == sp.ID_CONFIG_CUR_STEP:
            self._steps = (sp.get_signal(data, 0, 14), sp.get_signal(data, 14, 14))
        elif frame.msg_id == sp.ID_CONFIG_STEPS:
            self._microstepping = (sp.get_signal(data, 0, 3), sp.get_signal(data, 3, 3))
        elif frame.msg_id == sp.ID_STATUS_QUEUE:
            status = sp.decode_status_queue(data)
            if self._queue is None:
                # The robot counts Set_motors since its reset, not since this Connect. Nothing was
                # sent before this first answer (room() was 0), so start our count at the robot's.
                self._motors_sent = status.received
            self._queue = status
            self._status_asked = None  # answered: the next wait may ask again at once
        elif frame.msg_id == sp.ID_CONFIG_MOTION:
            self._motion = sp.decode_config_motion(data)


class _SerialTransport:
    def __init__(self, port: Any) -> None:
        self.port = port

    def write(self, data: bytes) -> None:
        self.port.write(data)

    def read_available(self) -> bytes:
        return bytes(self.port.read(4096))  # timeout=0: whatever is waiting

    def close(self) -> None:
        self.port.close()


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
            port = serial.serial_for_url(
                self.config.port, baudrate=self.config.baudrate, timeout=0, write_timeout=0.5
            )
        except (serial.SerialException, ValueError) as ex:
            raise ConnectionError(
                f"Could not open {self.config.port}: {ex}. Check the adapter's port in settings.yaml → serial."
            ) from ex
        self._connected(_SerialTransport(port))


class _SocketTransport:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock

    def write(self, data: bytes) -> None:
        self.sock.sendall(data)

    def read_available(self) -> bytes:
        chunks = []
        self.sock.setblocking(False)
        try:
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    raise ConnectionError("the RTT server closed the connection (OpenOCD stopped?)")
                chunks.append(chunk)
        except BlockingIOError:
            pass
        finally:
            self.sock.settimeout(1)
        return b"".join(chunks)

    def close(self) -> None:
        self.sock.close()


SERVER_START_TIMEOUT_S: float = 10.0


class RttMotorLink(StreamMotorLink):
    """RTT over the ST-Link: OpenOCD serves the firmware's RTT channel 0 on a TCP port.

    With ``rtt.start_server`` (default) the link starts OpenOCD itself when nothing listens
    on the port yet, and stops it again on close. Its output goes to logs/openocd.log.
    """

    def __init__(self, config: RttConfig, motor: MotorConfig) -> None:
        super().__init__(motor)
        self.config = config
        self._server: subprocess.Popen[bytes] | None = None

    @property
    def description(self) -> str:
        return f"RTT · ST-Link · {self.config.host}:{self.config.port}"

    def open(self) -> None:
        try:
            sock = socket.create_connection((self.config.host, self.config.port), timeout=0.5)
        except OSError as ex:
            if not self.config.start_server:
                raise ConnectionError(
                    f"No RTT server at {self.config.host}:{self.config.port} ({ex}). Start it in the firmware "
                    "folder: openocd -f openocd.cfg -f rtt_server.cfg"
                ) from ex
            sock = self._start_server_and_connect()
        sock.settimeout(1)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # small frames, send at once
        self._connected(_SocketTransport(sock))

    def close(self) -> None:
        super().close()
        server, self._server = self._server, None
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:  # pragma: no cover - OpenOCD normally exits at once
                server.kill()
            self.logger.info("RTT server (OpenOCD) stopped")

    # ----------------------------------------------------------- the server
    def _firmware_dir(self) -> Path:
        path = Path(self.config.firmware_dir)
        return path if path.is_absolute() else (DEFAULT_CONFIG_PATH.parent / path).resolve()

    def _find_openocd(self) -> str:
        if self.config.openocd:
            return self.config.openocd
        found = shutil.which("openocd")
        if found:
            return found
        xpacks = os.path.join(os.environ.get("APPDATA", ""), "xPacks", "@xpack-dev-tools", "openocd")
        candidates = sorted(glob.glob(os.path.join(xpacks, "*", ".content", "bin", "openocd*")))
        if candidates:
            return candidates[-1]  # newest version
        raise ConnectionError(
            "OpenOCD not found. Install it (npx xpm install --global @xpack-dev-tools/openocd@latest) "
            "or set rtt.openocd in 0_Settings/settings.yaml."
        )

    def _spawn_server(self, log_path: Path) -> "subprocess.Popen[bytes]":
        firmware = self._firmware_dir()
        for name in ("openocd.cfg", "rtt_server.cfg"):
            if not (firmware / name).exists():
                raise ConnectionError(f"{name} not found in {firmware}. Check rtt.firmware_dir in settings.yaml.")
        command = [self._find_openocd(), "-f", "openocd.cfg", "-f", "rtt_server.cfg"]
        self.logger.info("Starting RTT server: %s (in %s)", " ".join(command), firmware)
        with log_path.open("wb") as log:
            return subprocess.Popen(
                command,
                cwd=firmware,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

    def _start_server_and_connect(self) -> socket.socket:
        log_dir().mkdir(exist_ok=True)
        log_path = log_dir() / "openocd.log"
        self._server = self._spawn_server(log_path)
        deadline = time.monotonic() + SERVER_START_TIMEOUT_S
        while time.monotonic() < deadline:
            if self._server.poll() is not None:
                self._server = None
                raise ConnectionError(f"OpenOCD stopped: {_last_lines(log_path)}")
            try:
                return socket.create_connection((self.config.host, self.config.port), timeout=0.5)
            except OSError:
                time.sleep(0.2)
        self.close()
        raise ConnectionError(f"OpenOCD did not open port {self.config.port}: {_last_lines(log_path)}")


def _last_lines(path: Path, count: int = 3) -> str:
    """The end of OpenOCD's output, where it says what went wrong."""
    try:
        lines = [line.strip() for line in path.read_text(errors="replace").splitlines() if line.strip()]
    except OSError:
        return "no output"
    errors = [line for line in lines if line.startswith("Error")] or lines
    return " / ".join(errors[-count:]) or "no output"
