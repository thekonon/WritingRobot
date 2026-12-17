"""CanMotorLink: the real MotorLink, tested on python-can's virtual bus."""

import math
from types import SimpleNamespace

import can
import pytest

from src.communication import can_handler
from src.config import CanConfig
from src.gui.motor_link import CanMotorLink


def test_sends_both_motor_angles_over_the_bus():
    link = CanMotorLink(CanConfig(interface="virtual", channel="test_motor_link", bitrate=250000))
    assert link.description == "virtual · test_motor_link · 250 kbit/s"
    with can.interface.Bus(channel="test_motor_link", interface="virtual") as listener:
        link.open()
        try:
            assert link.is_connected
            link.send_motor_angles(math.radians(180), math.radians(90))
            msg = listener.recv(timeout=1)
        finally:
            link.close()
    assert not link.is_connected
    assert list(msg.data) == [0, 180, 0, 0, 0, 90, 0, 0]  # degrees, interim format


def test_socketcan_on_windows_explains_what_to_do(monkeypatch):
    monkeypatch.setattr(can_handler, "os", SimpleNamespace(name="nt"))  # pretend to be Windows anywhere
    with pytest.raises(ConnectionError, match="interface: virtual"):
        CanMotorLink(CanConfig(interface="socketcan")).open()


def test_bus_errors_become_connection_errors(monkeypatch):
    def no_bus(**_kwargs):
        raise OSError("device busy")

    monkeypatch.setattr(can.interface, "Bus", no_bus)
    with pytest.raises(ConnectionError, match="Could not open can7: device busy"):
        CanMotorLink(CanConfig(interface="virtual", channel="can7")).open()
