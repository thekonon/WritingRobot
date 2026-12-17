"""Stream framing (UART/RTT) and angle ↔ step conversion.

The byte strings marked "firmware" were produced by the firmware's own
stream_frame/can_protocol code (host build), so these tests pin both sides to the
same wire format.
"""

import math

import pytest

from src.communication import MotorUnits
from src.communication import stream_protocol as sp
from src.config import MotorConfig

FW_SET_MOTORS_1000_M200 = bytes.fromhex("A5 0A 00 08 E8 03 00 00 38 FF FF FF E2")
FW_REQ_ALL = bytes.fromhex("A5 32 00 01 0F BD")
FW_REPLIES = bytes.fromhex(
    "A5 64 00 01 24 E4"  # Config_steps 4, 4
    "A5 65 00 04 00 00 00 00 C1"  # Config_cur_step 0, 0
    "A5 66 00 08 64 40 06 64 40 06 32 00 E4"  # Config_lengths 100 x4, 50
    "A5 67 00 02 00 01 54"  # Config_firmware 0.1
)


def test_status_queue_and_req_mcu_queue_bit():
    # Payload of firmware encode(StatusQueue{7, 32, 0xBEEF, true}), see 2_Firmware/test/test_comm.cpp
    status = sp.decode_status_queue(bytes([7, 32, 0xEF, 0xBE, 1]))
    assert status == sp.QueueStatus(free_slots=7, queue_size=32, received=0xBEEF, moving=True)
    assert sp.req_mcu_payload(queue=True) == bytes([0x10])
    assert sp.req_mcu_payload(True, True, True, True, True) == bytes([0x1F])


def test_crc8_check_value():
    assert sp.crc8(b"123456789") == 0xF4  # standard CRC-8 (poly 0x07) check value


def test_encode_matches_firmware():
    payload = sp.set_motors_payload(1000, -200)
    assert sp.encode_frame(sp.ID_SET_MOTORS, payload) == FW_SET_MOTORS_1000_M200
    assert sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(True, True, True, True)) == FW_REQ_ALL


def test_decode_firmware_replies():
    frames = sp.FrameDecoder().feed(FW_REPLIES)
    assert [f.msg_id for f in frames] == [100, 101, 102, 103]
    steps, cur, lengths, firmware = (f.payload for f in frames)
    assert (sp.get_signal(steps, 0, 3), sp.get_signal(steps, 3, 3)) == (4, 4)
    assert (sp.get_signal(cur, 0, 14), sp.get_signal(cur, 14, 14)) == (0, 0)
    assert [sp.get_signal(lengths, 12 * i, 12) for i in range(5)] == [100, 100, 100, 100, 50]
    assert (sp.get_signal(firmware, 0, 8), sp.get_signal(firmware, 8, 8)) == (0, 1)


def test_decoder_handles_split_input_and_resyncs():
    decoder = sp.FrameDecoder()
    corrupt = bytearray(FW_SET_MOTORS_1000_M200)
    corrupt[6] ^= 0xFF
    stream = b"\x00\x13" + bytes(corrupt) + b"\xa5\x0a\x00\x09" + FW_SET_MOTORS_1000_M200
    frames = []
    for i in range(len(stream)):  # one byte at a time, as a UART delivers it
        frames += decoder.feed(stream[i : i + 1])
    assert frames == [sp.Frame(sp.ID_SET_MOTORS, FW_SET_MOTORS_1000_M200[4:-1])]
    assert decoder.errors >= 2  # bad CRC and DLC 9


def test_encode_rejects_bad_frames():
    with pytest.raises(ValueError):
        sp.encode_frame(0x800, b"")
    with pytest.raises(ValueError):
        sp.encode_frame(1, bytes(9))


def test_set_motors_wraps_negative_steps():
    assert sp.set_motors_payload(-1, 0)[:4] == b"\xff\xff\xff\xff"
    assert sp.get_signal(sp.set_motors_payload(5, 7), 32, 32) == 7


def test_motor_units():
    units = MotorUnits(MotorConfig(steps_per_rev=200, microstepping=16, gear_ratio=3))
    assert units.steps_per_arm_rev == 9600
    assert units.angle_to_steps(2 * math.pi) == 9600
    assert units.angle_to_steps(-math.pi / 2) == -2400
    assert units.angle_to_steps(math.radians(0.01)) == 0  # rounds to the nearest step
    assert units.steps_to_angle(4800) == pytest.approx(math.pi)


# Bytes pinned in 2_Firmware/test/test_protocol.cpp
FW_SET_MOTION_1500_50000 = bytes.fromhex("A5 14 00 05 DC 05 50 C3 00 B5")
FW_CONFIG_MOTION_3000_20000_PENDING = bytes.fromhex("A5 69 00 06 B8 0B 20 4E 00 01 B9")


def test_set_motion_matches_firmware():
    assert sp.encode_frame(sp.ID_SET_MOTION, sp.set_motion_payload(1500, 50000)) == FW_SET_MOTION_1500_50000
    assert sp.set_motion_payload(0xFFFF, 0xFF_FFFF) == bytes([0xFF] * 5)


@pytest.mark.parametrize("limits", [(0, 1000), (1000, 0), (0x10000, 1000), (1000, 0x100_0000)])
def test_set_motion_refuses_values_that_do_not_fit(limits):
    with pytest.raises(ValueError, match="out of range"):
        sp.set_motion_payload(*limits)


def test_config_motion_and_req_mcu_motion_bit():
    (frame,) = sp.FrameDecoder().feed(FW_CONFIG_MOTION_3000_20000_PENDING)
    assert frame.msg_id == sp.ID_CONFIG_MOTION
    assert sp.decode_config_motion(frame.payload) == sp.MotionStatus(3000, 20000, pending=True)
    assert sp.decode_config_motion(bytes(6)).pending is False
    assert sp.req_mcu_payload(motion=True) == bytes([0x20])
    assert sp.req_mcu_payload(True, True, True, True, True, True) == bytes([0x3F])
