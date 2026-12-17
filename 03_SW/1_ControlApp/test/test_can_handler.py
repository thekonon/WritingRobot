import can
import pytest

from src.communication import CANCommunicationHandler, MotorDataFrame
from src.config import CanConfig


def test_two_motor_frame_layout():
    """B-05: motor 0 → bytes 0-3, motor 1 → bytes 4-7, neither overwrites the other."""
    frame = MotorDataFrame(total_motors=2)
    frame.set_data([1, 1, 1, 1], motor=0)
    frame.set_data([2, 2, 2, 2], motor=1)
    assert frame.data == [1, 1, 1, 1, 2, 2, 2, 2]
    assert list(frame.get_msg().data) == [1, 1, 1, 1, 2, 2, 2, 2]


def test_single_motor_frame_is_4_bytes():
    frame = MotorDataFrame(total_motors=1)
    frame.set_data([9, 8, 7, 6])
    assert frame.get_msg().dlc == 4


@pytest.mark.parametrize("data, motor", [([1, 2, 3], 0), ([1, 2, 3, 4], 2)])
def test_invalid_frame_data(data, motor):
    with pytest.raises(ValueError):
        MotorDataFrame(total_motors=2).set_data(data, motor)


def test_send_requires_connection():
    with pytest.raises(ValueError):
        CANCommunicationHandler().send_data("MotorDataFrame")


def test_send_over_virtual_bus():
    config = CanConfig(interface="virtual", channel="test_send_over_virtual_bus")
    handler = CANCommunicationHandler(config)
    with can.interface.Bus(channel=config.channel, interface="virtual") as listener:
        handler.init_communication()
        try:
            handler.motor_data_frame.set_data([1, 2, 3, 4], motor=1)
            handler.send_data("MotorDataFrame")
            msg = listener.recv(timeout=1)
        finally:
            handler.end_communication()
    assert msg is not None
    assert list(msg.data) == [0, 0, 0, 0, 1, 2, 3, 4]
    assert not handler.is_connected
