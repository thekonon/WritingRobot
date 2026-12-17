"""MotorCAN.csv messages over a byte stream (UART, RTT), bypassing CAN.

The payloads are exactly the CAN payloads; a frame only adds what CAN gives for free:

    byte 0      0xA5                start of frame
    byte 1..2   ID, little-endian   the CAN ID (e.g. 10 = Set_motors)
    byte 3      DLC                 0..8
    byte 4..    payload             DLC bytes
    last        CRC-8               poly 0x07, init 0x00, over bytes 1 .. 3+DLC

Mirrors 03_SW/2_Firmware/Core/Src/stream_frame.cpp. Signals use the Intel (little-endian)
bit layout the firmware assumes (docs/04_communication.md).
"""

from dataclasses import dataclass

SOF: int = 0xA5
MAX_DLC: int = 8

# Message IDs from MotorCAN.csv
ID_SET_MOTORS: int = 10
ID_SET_STEPS: int = 15
ID_SET_MOTION: int = 20
ID_REQ_MCU: int = 50
ID_CONFIG_STEPS: int = 100
ID_CONFIG_CUR_STEP: int = 101
ID_CONFIG_LENGTHS: int = 102
ID_CONFIG_FIRMWARE: int = 103
ID_STATUS_QUEUE: int = 104
ID_CONFIG_MOTION: int = 105

UINT32_MASK: int = 0xFFFF_FFFF
MAX_VELOCITY_MAX: int = 0xFFFF  # Set_motion: 16 bits [steps/s]
ACCELERATION_MAX: int = 0xFF_FFFF  # Set_motion: 24 bits [steps/s²]


def crc8(data: bytes, crc: int = 0) -> int:
    """CRC-8, polynomial 0x07, initial value 0, no reflection (check value of b'123456789' = 0xF4)."""
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode_frame(msg_id: int, payload: bytes) -> bytes:
    if not 0 <= msg_id <= 0x7FF:
        raise ValueError(f"ID {msg_id} is not a standard 11-bit CAN ID")
    if len(payload) > MAX_DLC:
        raise ValueError(f"payload of {len(payload)} bytes; at most {MAX_DLC}")
    body = bytes([msg_id & 0xFF, msg_id >> 8, len(payload)]) + bytes(payload)
    return bytes([SOF]) + body + bytes([crc8(body)])


@dataclass(frozen=True)
class Frame:
    msg_id: int
    payload: bytes


class FrameDecoder:
    """Byte-stream parser; resynchronises on the next start byte after a bad frame."""

    def __init__(self) -> None:
        self.errors: int = 0
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[Frame]:
        """Add received bytes; return the complete, valid frames they finish."""
        self._buffer.extend(data)
        frames: list[Frame] = []
        while True:
            start = self._buffer.find(SOF)
            if start < 0:
                self._buffer.clear()
                return frames
            del self._buffer[:start]
            if len(self._buffer) < 4:
                return frames  # header incomplete
            dlc = self._buffer[3]
            if dlc > MAX_DLC:
                self.errors += 1
                del self._buffer[:1]  # not a real start byte; look for the next one
                continue
            size = 4 + dlc + 1
            if len(self._buffer) < size:
                return frames  # wait for the rest
            frame = bytes(self._buffer[:size])
            if crc8(frame[1:-1]) != frame[-1]:
                self.errors += 1
                del self._buffer[:1]
                continue
            del self._buffer[:size]
            frames.append(Frame(frame[1] | (frame[2] << 8), frame[4:-1]))


# ------------------------------------------------------------------ messages


def set_motors_payload(steps_1: int, steps_2: int) -> bytes:
    """Set_motors: two 32-bit targets @ bit 0 and 32. Negative steps go as two's complement."""
    return (steps_1 & UINT32_MASK).to_bytes(4, "little") + (steps_2 & UINT32_MASK).to_bytes(4, "little")


def req_mcu_payload(microsteps: bool = False, cur_steps: bool = False, lengths: bool = False,
                    firmware: bool = False, queue: bool = False, motion: bool = False) -> bytes:
    """Req_mcu: one request flag per reply message, bits 0..5 (4 = Status_queue, 5 = Config_motion)."""
    return bytes([
        int(microsteps) | int(cur_steps) << 1 | int(lengths) << 2 | int(firmware) << 3 | int(queue) << 4
        | int(motion) << 5
    ])


def set_motion_payload(max_velocity: int, acceleration: int) -> bytes:
    """Set_motion: max velocity 16@0 [steps/s], acceleration 24@16 [steps/s²]."""
    if not 0 < max_velocity <= MAX_VELOCITY_MAX or not 0 < acceleration <= ACCELERATION_MAX:
        raise ValueError(f"motion limits out of range: {max_velocity} steps/s, {acceleration} steps/s²")
    return max_velocity.to_bytes(2, "little") + acceleration.to_bytes(3, "little")


@dataclass(frozen=True)
class MotionStatus:
    """Config_motion (ID 105): the motion limits the firmware uses."""

    max_velocity: int  # [steps/s]
    acceleration: int  # [steps/s²]
    pending: bool  # a Set_motion waits until the motors have stopped (lower acceleration)


def decode_config_motion(payload: bytes) -> MotionStatus:
    return MotionStatus(get_signal(payload, 0, 16), get_signal(payload, 16, 24), bool(get_signal(payload, 40, 1)))


@dataclass(frozen=True)
class QueueStatus:
    """Status_queue (ID 104): room in the firmware's motion queue, for flow control.

    The app may send ``free_slots - (sent - received)`` more Set_motors now, where *sent* is
    its own count of Set_motors and *received* the firmware's (both mod 65536).
    """

    free_slots: int
    queue_size: int
    received: int
    moving: bool


def decode_status_queue(payload: bytes) -> QueueStatus:
    return QueueStatus(
        get_signal(payload, 0, 8), get_signal(payload, 8, 8), get_signal(payload, 16, 16),
        bool(get_signal(payload, 32, 1)),
    )


def get_signal(payload: bytes, start_bit: int, length: int) -> int:
    """Read an unsigned signal (Intel layout) from a payload."""
    return (int.from_bytes(payload.ljust(8, b"\0"), "little") >> start_bit) & ((1 << length) - 1)
