"""The real MotorLinks: CAN on python-can's virtual bus, UART on pyserial's loop://,
RTT on a local TCP socket standing in for OpenOCD."""

import builtins
import math
import socket
from types import SimpleNamespace

import can
import pytest

from src.communication import can_handler
from src.communication import stream_protocol as sp
from src.config import CanConfig, MotorConfig, RttConfig, SerialConfig
from src.gui.motor_link import CanMotorLink, RttMotorLink, SerialMotorLink, StreamMotorLink

MOTOR = MotorConfig(steps_per_rev=200, microstepping=16, gear_ratio=3)  # 9600 steps per arm turn


def test_serial_link_sends_set_motors_frames():
    link = SerialMotorLink(SerialConfig(port="loop://", baudrate=115200), MOTOR)
    assert link.description == "UART · loop:// · 115200 Bd"
    link.open()
    try:
        assert link.is_connected
        link.send_motor_angles(math.pi / 2, -math.pi)
        echoed = link._transport.read(64)  # loop:// hands back what was written
    finally:
        link.close()
    assert not link.is_connected
    (frame,) = sp.FrameDecoder().feed(echoed)
    assert frame.msg_id == sp.ID_SET_MOTORS
    assert frame.payload == sp.set_motors_payload(2400, -4800)


def test_stream_keep_alive_is_an_empty_req_mcu():
    link = SerialMotorLink(SerialConfig(port="loop://"), MOTOR)
    link.keep_alive()  # not connected: nothing to do
    link.open()
    try:
        link.keep_alive()
        echoed = link._transport.read(64)
    finally:
        link.close()
    assert echoed == bytes.fromhex("A5 32 00 01 00") + bytes([sp.crc8(bytes.fromhex("32 00 01 00"))])
    CanMotorLink(CanConfig(interface="virtual")).keep_alive()  # CAN: no-op


def test_serial_link_bad_port():
    with pytest.raises(ConnectionError, match="Could not open COM_DOES_NOT_EXIST"):
        SerialMotorLink(SerialConfig(port="COM_DOES_NOT_EXIST"), MOTOR).open()


def test_serial_link_without_pyserial(monkeypatch):
    real_import = builtins.__import__

    def no_serial(name, *args, **kwargs):
        if name == "serial":
            raise ImportError("no pyserial")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_serial)
    with pytest.raises(ConnectionError, match="pyserial"):
        SerialMotorLink(SerialConfig(), MOTOR).open()


def test_stream_link_send_needs_connection():
    with pytest.raises(ConnectionError):
        SerialMotorLink(SerialConfig(), MOTOR).send_motor_angles(0, 0)
    SerialMotorLink(SerialConfig(), MOTOR).close()  # closing twice / unopened is harmless


def test_stream_link_base_needs_a_transport():
    base = StreamMotorLink(MOTOR)
    with pytest.raises(NotImplementedError):
        base.description
    with pytest.raises(NotImplementedError):
        base.open()


def test_rtt_link_sends_over_tcp():
    with socket.create_server(("127.0.0.1", 0)) as server:  # stands in for OpenOCD's RTT server
        port = server.getsockname()[1]
        link = RttMotorLink(RttConfig(host="127.0.0.1", port=port), MOTOR)
        assert link.description == f"RTT · ST-Link · 127.0.0.1:{port}"
        link.open()
        connection, _ = server.accept()
        with connection:
            connection.settimeout(1)
            link.send_motor_angles(0.0, 2 * math.pi)
            received = connection.recv(64)
            link.close()
    (frame,) = sp.FrameDecoder().feed(received)
    assert frame.payload == sp.set_motors_payload(0, 9600)


def test_rtt_link_without_server_explains_what_to_do():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]  # a port that is free once the server closes
    with pytest.raises(ConnectionError, match="rtt_server.cfg"):
        RttMotorLink(RttConfig(port=port), MOTOR).open()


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
