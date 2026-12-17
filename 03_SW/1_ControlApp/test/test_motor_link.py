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
REQ_ALL = sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(True, True, True, True, True, True))
REQ_QUEUE = sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(queue=True))


def status_frame(free: int = 32, received: int = 0, size: int = 32, moving: bool = False) -> bytes:
    """Status_queue as the firmware sends it (layout pinned in test_stream_protocol.py)."""
    payload = bytes([free, size]) + received.to_bytes(2, "little") + bytes([int(moving)])
    return sp.encode_frame(sp.ID_STATUS_QUEUE, payload)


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
        hello = link._transport.port.read(64)  # loop:// hands back what was written
        assert link.pending_points == 1  # no Status_queue yet: the point waits
        link._transport.port.write(status_frame(free=32))  # the robot has room
        info = link.poll()
        move = link._transport.port.read(64)
    finally:
        link.close()
    assert not link.is_connected
    assert hello == REQ_ALL  # on connect: firmware, steps, lengths, microstepping, queue
    assert frames_of(move) == [sp.Frame(sp.ID_SET_MOTORS, sp.set_motors_payload(2400, -4800))]
    assert link.pending_points == 0
    assert (info.queue_free, info.queue_size, info.moving, info.pending) == (31, 32, False, 0)


def open_loop_link() -> SerialMotorLink:
    link = SerialMotorLink(SerialConfig(port="loop://"), MOTOR)
    link.open()
    link._transport.port.read(64)  # drop the connect request
    return link


def sent_set_motors(link) -> list[tuple[int, int]]:
    frames = frames_of(link._transport.port.read(4096))
    return [
        (sp.get_signal(f.payload, 0, 32), sp.get_signal(f.payload, 32, 32))
        for f in frames
        if f.msg_id == sp.ID_SET_MOTORS
    ]


def test_points_wait_in_order_while_the_robot_queue_is_full():
    link = open_loop_link()
    try:
        link._transport.port.write(status_frame(free=2))
        link.poll()
        for i in range(1, 6):
            link.send_motor_angles(i * 2 * math.pi / 9600, 0.0)  # 1, 2, ... 5 steps
        assert sent_set_motors(link) == [(1, 0), (2, 0)]  # room for 2
        assert link.pending_points == 3
        assert link.room() == 0

        # The robot planned both and moved one away: 3 free, both received
        link._transport.port.write(status_frame(free=3, received=2, moving=True))
        info = link.poll()
        assert sent_set_motors(link) == [(3, 0), (4, 0), (5, 0)]
        assert link.pending_points == 0 and info.pending == 0 and info.moving
    finally:
        link.close()


def test_a_full_robot_is_asked_for_its_queue_until_there_is_room(monkeypatch):
    link = open_loop_link()
    try:
        link._transport.port.write(status_frame(free=0))
        link.poll()
        link.send_motor_angles(1.0, 1.0)
        assert frames_of(link._transport.port.read(64)) == frames_of(REQ_QUEUE)  # answered: ask again at once
        link.poll()
        assert link._transport.port.read(64) == b""  # asked 0.2 s ago: wait for the answer
        monkeypatch.setattr(motor_link, "STATUS_RETRY_S", 0.0)
        link.poll()
        assert frames_of(link._transport.port.read(64)) == frames_of(REQ_QUEUE)  # lost answer: ask again
    finally:
        link.close()


def test_in_flight_count_wraps_with_the_16_bit_counter():
    link = open_loop_link()
    try:
        link._motors_sent = 0xFFFF
        link._transport.port.write(status_frame(free=4, received=0xFFFF))
        link.poll()
        link.send_motor_angles(1.0, 1.0)  # the 65536th Set_motors: our count wraps to 0
        assert link._motors_sent == 0
        assert link.room() == 3  # one in flight, also across the wrap
    finally:
        link.close()


def test_reconnect_takes_over_the_robots_count():
    """Found on the board: the robot counts Set_motors since *its* reset. After a reconnect the
    app's count started at 0 again, so 0 - 2 looked like 65534 in flight and nothing was sent."""
    link = open_loop_link()
    try:
        link.send_motor_angles(1.0, 1.0)
        link._transport.port.read(64)
        link._transport.port.write(status_frame(free=32, received=2))  # two from an earlier session
        info = link.poll()
        assert sent_set_motors(link) == [(link.units.angle_to_steps(1.0),) * 2]
        assert info.pending == 0 and info.queue_free == 31
        assert link._motors_sent == 3
    finally:
        link.close()


def test_same_point_twice_is_sent_once():
    link = open_loop_link()
    try:
        link._transport.port.write(status_frame())
        link.poll()
        link.send_motor_angles(1.0, 2.0)
        link.send_motor_angles(1.0, 2.0)
        assert len(sent_set_motors(link)) == 1
    finally:
        link.close()


def test_too_many_waiting_points_are_dropped_with_one_warning(monkeypatch, caplog):
    monkeypatch.setattr(motor_link, "MAX_PENDING_POINTS", 2)
    link = open_loop_link()
    try:
        for i in range(5):
            link.send_motor_angles(i * 0.01, 0.0)
        assert link.pending_points == 2
        assert caplog.text.count("Robot too slow") == 1
        link._transport.port.write(status_frame())
        link.poll()  # all sent: a new overflow would warn again
        assert link.pending_points == 0 and not link._overflow_logged
    finally:
        link.close()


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
    assert echoed == sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(cur_steps=True, queue=True, motion=True))
    link = CanMotorLink(CanConfig(interface="virtual"))
    link.keep_alive()  # CAN: no-op
    assert link.poll() is None
    assert link.pending_points == 0  # interim CAN: sent at once, no flow control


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


def test_motion_limits_go_out_at_once_and_the_answer_is_shown():
    link = open_loop_link()  # no Status_queue yet: points would wait, limits do not
    try:
        link.set_motion_limits(1500, 50000)
        assert link._transport.port.read(64) == sp.encode_frame(sp.ID_SET_MOTION, sp.set_motion_payload(1500, 50000))
        assert link.poll().motion is None  # our echo is not an answer
        link._transport.port.write(sp.encode_frame(sp.ID_CONFIG_MOTION, bytes.fromhex("DC 05 50 C3 00 01")))
        info = link.poll()
        assert info.motion == (1500, 50000) and info.motion_pending
    finally:
        link.close()
    CanMotorLink(CanConfig(interface="virtual")).set_motion_limits(1500, 50000)  # interim CAN: ignored


def test_stream_link_send_needs_connection():
    with pytest.raises(ConnectionError):
        SerialMotorLink(SerialConfig(), MOTOR).send_motor_angles(0, 0)
    with pytest.raises(ConnectionError):
        SerialMotorLink(SerialConfig(), MOTOR).set_motion_limits(1000, 1000)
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
            link.send_motor_angles(0.0, 2 * math.pi)  # waits for Status_queue
            connection.sendall(FW_REPLIES + status_frame())
            time.sleep(0.05)
            assert link.poll().firmware == (0, 1)
            assert frames_of(connection.recv(64))[0].payload == sp.set_motors_payload(0, 9600)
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
