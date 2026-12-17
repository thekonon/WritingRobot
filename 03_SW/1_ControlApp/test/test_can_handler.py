import can
import pytest

from src.communication import CANCommunicationHandler, MotorDataFrame, can_handler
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


def test_frame_supports_only_one_or_two_motors():
    with pytest.raises(ValueError):
        MotorDataFrame(total_motors=3)


def test_unknown_message_type():
    handler = CANCommunicationHandler(CanConfig(interface="virtual", channel="test_unknown_type"))
    handler.init_communication()
    try:
        with pytest.raises(ValueError, match="Unknown message type"):
            handler.send_data("NoSuchFrame")
    finally:
        handler.end_communication()


def test_end_without_connection_does_nothing():
    handler = CANCommunicationHandler()
    handler.end_communication()
    assert not handler.is_connected


class FakeOs:
    """Stands in for the os module: records shell commands instead of running them."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.commands: list[str] = []

    def system(self, command: str) -> int:
        self.commands.append(command)
        return 0


class FakeBus:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.is_shut_down = False

    def shutdown(self) -> None:
        self.is_shut_down = True


def test_socketcan_is_refused_on_windows(monkeypatch):
    monkeypatch.setattr(can_handler, "os", FakeOs("nt"))
    with pytest.raises(NotImplementedError):
        CANCommunicationHandler(CanConfig(interface="socketcan")).init_communication()


def test_socketcan_brings_the_interface_up_and_down(monkeypatch):
    fake_os = FakeOs("posix")
    monkeypatch.setattr(can_handler, "os", fake_os)
    monkeypatch.setattr(can.interface, "Bus", FakeBus)
    handler = CANCommunicationHandler(CanConfig(interface="socketcan", channel="can0", bitrate=125000))
    handler.init_communication()
    bus = handler.bus
    assert bus.kwargs == {"channel": "can0", "interface": "socketcan", "bitrate": 125000}
    handler.end_communication()
    assert bus.is_shut_down
    assert fake_os.commands == [
        "sudo ip link set can0 up type can bitrate 125000",
        "sudo ip link set can0 down",
    ]
