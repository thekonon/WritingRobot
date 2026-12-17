"""The real MotorLinks: CAN on python-can's virtual bus, UART on pyserial's loop://,
RTT on a local TCP socket standing in for OpenOCD (whose start is faked)."""

import builtins
import math
import socket
import sys
import threading
import time
from types import SimpleNamespace

import can
import pytest

from src.communication import can_handler
from src.communication import stream_protocol as sp
from src.config import CanConfig, MotorConfig, RttConfig, SerialConfig
from src.gui import motor_link
from src.gui.motor_link import CanMotorLink, RttMotorLink, SerialMotorLink, StreamMotorLink

from .test_stream_protocol import FW_REPLIES

MOTOR = MotorConfig(steps_per_rev=200, microstepping=16, gear_ratio=3)  # 9600 steps per arm turn
REQ_ALL = sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(True, True, True, True))


def frames_of(data: bytes) -> list[sp.Frame]:
    return sp.FrameDecoder().feed(data)


# ------------------------------------------------------------------ UART (loop://)


def test_serial_link_asks_the_robot_then_sends_set_motors():
    link = SerialMotorLink(SerialConfig(port="loop://", baudrate=115200), MOTOR)
    assert link.description == "UART · loop:// · 115200 Bd"
    link.open()
    try:
        assert link.is_connected
        link.send_motor_angles(math.pi / 2, -math.pi)
        echoed = link._transport.port.read(64)  # loop:// hands back what was written
    finally:
        link.close()
    assert not link.is_connected
    hello, move = frames_of(echoed)
    assert hello == frames_of(REQ_ALL)[0]  # on connect: firmware, steps, lengths, microstepping
    assert move == sp.Frame(sp.ID_SET_MOTORS, sp.set_motors_payload(2400, -4800))


def test_keep_alive_asks_for_the_step_counters():
    link = SerialMotorLink(SerialConfig(port="loop://"), MOTOR)
    link.keep_alive()  # not connected: nothing to do
    link.open()
    try:
        link._transport.port.read(64)  # drop the connect request
        link.keep_alive()
        echoed = link._transport.port.read(64)
    finally:
        link.close()
    assert echoed == sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(cur_steps=True))
    link = CanMotorLink(CanConfig(interface="virtual"))
    link.keep_alive()  # CAN: no-op
    assert link.poll() is None


def test_poll_decodes_the_robots_replies():
    link = SerialMotorLink(SerialConfig(port="loop://"), MOTOR)
    info = link.poll()  # not connected: empty info
    assert info.frames_received == 0 and info.seconds_since_reply is None
    link.open()
    try:
        silent = link.poll()  # our own echoed request is not a reply
        assert silent.frames_sent == 1 and silent.frames_received == 0 and silent.firmware is None
        link._transport.port.write(FW_REPLIES)  # what the firmware answers to Req_mcu(all)
        info = link.poll()
    finally:
        link.close()
    assert info.frames_received == 4
    assert info.firmware == (0, 1)
    assert info.microstepping == (4, 4)
    assert info.steps == (0, 0)
    assert 0 <= info.seconds_since_reply < 1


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


# ------------------------------------------------------------------ RTT (TCP)


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]  # free again once the server closes


def test_rtt_link_talks_both_ways_over_tcp():
    with socket.create_server(("127.0.0.1", 0)) as server:  # stands in for OpenOCD's RTT server
        port = server.getsockname()[1]
        link = RttMotorLink(RttConfig(port=port, start_server=False), MOTOR)
        assert link.description == f"RTT · ST-Link · 127.0.0.1:{port}"
        link.open()
        connection, _ = server.accept()
        with connection:
            connection.settimeout(1)
            assert connection.recv(64) == REQ_ALL
            link.send_motor_angles(0.0, 2 * math.pi)
            assert frames_of(connection.recv(64))[0].payload == sp.set_motors_payload(0, 9600)
            connection.sendall(FW_REPLIES)
            time.sleep(0.05)
            assert link.poll().firmware == (0, 1)
        with pytest.raises(ConnectionError, match="closed the connection"):
            link.poll()  # the server went away
        link.close()


def test_rtt_link_without_server_explains_what_to_do():
    with pytest.raises(ConnectionError, match="rtt_server.cfg"):
        RttMotorLink(RttConfig(port=free_port(), start_server=False), MOTOR).open()


class FakeServerProcess:
    """Stands in for the OpenOCD process the link starts."""

    def __init__(self, port: int | None, exit_code: int | None = None) -> None:
        self.exit_code = exit_code
        self.terminated = False
        self._server: socket.socket | None = None
        if port is not None:  # open the port a little later, as OpenOCD does
            threading.Timer(0.3, self._listen, args=(port,)).start()

    def _listen(self, port: int) -> None:
        self._server = socket.create_server(("127.0.0.1", port))

    def poll(self) -> int | None:
        return self.exit_code

    def terminate(self) -> None:
        self.terminated = True
        if self._server is not None:
            self._server.close()

    def wait(self, timeout: float) -> int:
        return 0


def test_rtt_link_starts_and_stops_the_server(monkeypatch):
    port = free_port()
    fake = FakeServerProcess(port)
    monkeypatch.setattr(RttMotorLink, "_spawn_server", lambda self, log_path: fake)
    link = RttMotorLink(RttConfig(port=port), MOTOR)
    link.open()
    assert link.is_connected and link._server is fake
    link.close()
    assert fake.terminated and link._server is None


def test_rtt_server_that_exits_reports_its_error(monkeypatch, tmp_path):
    def spawn(self, log_path):
        log_path.write_text("Info : starting\nError: open failed\n")
        return FakeServerProcess(None, exit_code=1)

    monkeypatch.setattr(RttMotorLink, "_spawn_server", spawn)
    with pytest.raises(ConnectionError, match="OpenOCD stopped: Error: open failed"):
        RttMotorLink(RttConfig(port=free_port()), MOTOR).open()


def test_rtt_server_that_never_listens_times_out(monkeypatch):
    fake = FakeServerProcess(None)
    monkeypatch.setattr(RttMotorLink, "_spawn_server", lambda self, log_path: fake)
    monkeypatch.setattr(motor_link, "SERVER_START_TIMEOUT_S", 0.3)
    with pytest.raises(ConnectionError, match="did not open port"):
        RttMotorLink(RttConfig(port=free_port()), MOTOR).open()
    assert fake.terminated


def test_rtt_server_is_really_started(tmp_path):
    """The real Popen path, with Python standing in for openocd: it rejects the arguments and exits."""
    (tmp_path / "openocd.cfg").write_text("")
    (tmp_path / "rtt_server.cfg").write_text("")
    config = RttConfig(port=free_port(), openocd=sys.executable, firmware_dir=str(tmp_path))
    with pytest.raises(ConnectionError, match="OpenOCD stopped"):
        RttMotorLink(config, MOTOR).open()


def test_rtt_server_needs_the_firmware_configs(tmp_path):
    with pytest.raises(ConnectionError, match="openocd.cfg not found"):
        RttMotorLink(RttConfig(port=free_port(), firmware_dir=str(tmp_path)), MOTOR).open()


def test_firmware_dir_is_relative_to_the_config_file(tmp_path):
    assert RttMotorLink(RttConfig(), MOTOR)._firmware_dir().name == "2_Firmware"
    assert RttMotorLink(RttConfig(firmware_dir=str(tmp_path)), MOTOR)._firmware_dir() == tmp_path


def test_find_openocd(monkeypatch, tmp_path):
    assert RttMotorLink(RttConfig(openocd="C:/my/openocd.exe"), MOTOR)._find_openocd() == "C:/my/openocd.exe"
    link = RttMotorLink(RttConfig(), MOTOR)
    monkeypatch.setattr(motor_link.shutil, "which", lambda name: "/usr/bin/openocd")
    assert link._find_openocd() == "/usr/bin/openocd"

    monkeypatch.setattr(motor_link.shutil, "which", lambda name: None)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    with pytest.raises(ConnectionError, match="OpenOCD not found"):
        link._find_openocd()
    for version in ("0.12.0-6", "0.12.0-7.1"):
        binary = tmp_path / "xPacks" / "@xpack-dev-tools" / "openocd" / version / ".content" / "bin" / "openocd.exe"
        binary.parent.mkdir(parents=True)
        binary.write_text("")
    assert "0.12.0-7.1" in link._find_openocd()  # the newest one


def test_last_lines_of_the_server_log(tmp_path):
    log = tmp_path / "openocd.log"
    assert motor_link._last_lines(log) == "no output"
    log.write_text("")
    assert motor_link._last_lines(log) == "no output"
    log.write_text("Info : a\nInfo : b\nInfo : c\nInfo : d\n")
    assert motor_link._last_lines(log) == "Info : b / Info : c / Info : d"


# ------------------------------------------------------------------ CAN (virtual bus)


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
