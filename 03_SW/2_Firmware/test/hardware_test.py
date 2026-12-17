"""Hardware test of the motion queue on the real board, over RTT through the ST-Link.

Drives the robot with the ControlApp's own RttMotorLink (which starts OpenOCD) and measures
the steps on the chip: the duration of a movement is the DWT cycle count between its first and
last step interrupt, read from the firmware's stepDiag through OpenOCD's telnet port (4444).
Motors don't need to be connected. The board is reset first (the first Set_motors only syncs).

    cd 03_SW/1_ControlApp
    .venv/Scripts/python ../2_Firmware/test/hardware_test.py

Flash the current build first; stepDiag's address is read from build/WritingRobotFirmware.map.
Exit code 1 if a check fails.
"""

import math
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FIRMWARE.parent / "1_ControlApp"))
from src.communication import stream_protocol as sp  # noqa: E402
from src.config import load_config  # noqa: E402
from src.gui.motor_link import RttMotorLink  # noqa: E402


def diag_address() -> int:
    text = (FIRMWARE / "build" / "WritingRobotFirmware.map").read_text(errors="replace")
    match = re.search(r"^\s+(0x2[0-9a-fA-F]{7})\s+stepDiag\s*$", text, re.MULTILINE)
    if not match:
        sys.exit("stepDiag not found in build/WritingRobotFirmware.map: build the firmware first")
    return int(match.group(1), 16)


DIAG_ADDR = diag_address()
config = load_config()
TURN = 12000
V, A = config.motion.max_velocity, config.motion.acceleration
link = RttMotorLink(config.rtt, config.motor)
failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name} {detail}")
    if not ok:
        failures.append(name)


class Telnet:
    def __init__(self):
        self.sock = socket.create_connection(("127.0.0.1", 4444), timeout=2)
        self._read_until(b">")

    def _read_until(self, token):
        data = b""
        while token not in data:
            data += self.sock.recv(4096)
        return data

    def words(self, addr, count):
        self.sock.sendall(f"mdw 0x{addr:08x} {count}\n".encode())
        text = self._read_until(b">").decode(errors="replace")
        values = []
        for line in text.splitlines():
            m = re.search(r"0x[0-9a-fA-F]+:\s*((?:[0-9a-fA-F]{8}\s*)+)", line)  # a NUL comes first
            if m:
                values += [int(v, 16) for v in m.group(1).split()]
        return values[:count]


def diag():
    names = ["isr_max", "isr_last", "steps", "late", "first", "last", "movements", "next_max"]
    return dict(zip(names, telnet.words(DIAG_ADDR, 8)))


def angle(steps):
    return (steps % TURN) / TURN * 2 * math.pi


def status():
    link._write(sp.encode_frame(sp.ID_REQ_MCU, sp.req_mcu_payload(cur_steps=True, queue=True, motion=True)))
    time.sleep(0.03)
    return link.poll()


def wait_idle(timeout=15.0):
    """Until the app has sent everything and the robot's queue is empty and stopped."""
    end = time.monotonic() + timeout
    min_free = 99
    while time.monotonic() < end:
        info = status()
        if info.queue_free is not None:
            min_free = min(min_free, info.queue_free)
        if info.pending == 0 and info.moving is False and info.queue_free == info.queue_size:
            time.sleep(0.15)  # a status may be from just before the last step
            info = status()
            if info.moving is False:
                return info, min_free
    raise TimeoutError("robot did not finish")


def trapezoid(length, v=None, a=None):
    v, a = v or V, a or A
    ramp = v * v / (2 * a)
    if length >= 2 * ramp:
        return length / v + v / a
    return 2 * math.sqrt(length / a)


def first_step_delay(a=None):
    return math.sqrt(2 / (a or A))  # rest -> 1 step


def set_limits(v, a):
    link.set_motion_limits(v, a)
    for _ in range(50):
        info = status()
        if info.motion == (v, a):
            return info
    raise TimeoutError(f"no Config_motion {v}, {a}")


def movement(label, send, expected=None, tolerance=0.005):
    before = diag()
    t0 = time.monotonic()
    send()
    info, min_free = wait_idle()
    wall = time.monotonic() - t0
    after = diag()
    moves = after["movements"] - before["movements"]
    duration = ((after["last"] - after["first"]) & 0xFFFFFFFF) / 72e6
    steps = after["steps"] - before["steps"]
    print(f"[{label}] {steps} step interrupts, {moves} movement(s) from rest, on-chip {duration:.4f} s "
          f"(wall {wall:.2f} s), lowest free queue slots seen {min_free}, cur_step {info.steps}")
    if expected is not None:
        check(f"{label}: duration", abs(duration - expected) <= tolerance * expected,
              f"expected {expected:.4f} s ±{tolerance:.1%}, got {duration:.4f} s")
    check(f"{label}: no late periods", after["late"] == 0, f"late={after['late']}")
    return info, moves, steps, duration


# Reset the board, so the first Set_motors syncs the counters at 0
subprocess.run([link._find_openocd(), "-f", "openocd.cfg", "-c", "init; reset run; exit"],
               cwd=FIRMWARE, capture_output=True, check=True)
time.sleep(0.5)
link.open()
telnet = Telnet()
info = status()
for _ in range(50):
    if info.firmware is not None and info.queue_size is not None:
        break
    info = status()
print("firmware", info.firmware, "queue", info.queue_free, "/", info.queue_size, "steps", info.steps)
check("firmware 0.3", info.firmware == (0, 3))
check("limits from settings.yaml", info.motion == (V, A) and not info.motion_pending, str(info.motion))

# Sync: the first Set_motors only sets the counters (no movement)
before = diag()
link.send_motor_angles(angle(0), angle(0))
info, _ = wait_idle()
check("sync does not move", diag()["steps"] == before["steps"] and info.steps == (0, 0), str(info.steps))

# A: one long move, 6000 steps on the left motor -> trapezoid 2.15 s
info, moves, steps, _ = movement(
    "A single 6000", lambda: link.send_motor_angles(angle(6000), angle(0)),
    trapezoid(6000) - first_step_delay())
check("A: arrives", info.steps == (6000, 0), str(info.steps))
check("A: one movement, 6000 steps", moves == 1 and steps == 6000, f"{moves}, {steps}")


# B: the same way back as 100 points in a line (3x the queue): flow control + look-ahead keep full speed
def hundred_points():
    for i in range(1, 101):
        link.send_motor_angles(angle(6000 - 60 * i), angle(30 * i))


info, moves, steps, _ = movement("B 100 points in a line", hundred_points, trapezoid(6000) - first_step_delay())
check("B: arrives", info.steps == (0, 3000), str(info.steps))
check("B: never stopped in between", moves == 1, f"{moves} movements")

# C: there and back again: the reversal slows to max_speed_jump/2 but doesn't need a full stop
info, moves, steps, duration = movement(
    "C reversal", lambda: (link.send_motor_angles(angle(3000), angle(3000)),
                           link.send_motor_angles(angle(0), angle(3000))))
check("C: back at 0", info.steps == (0, 3000), str(info.steps))
check("C: 6000 steps", steps == 6000, str(steps))
check("C: faster than two separate moves", duration < 2 * trapezoid(3000), f"{duration:.3f} < {2 * trapezoid(3000):.3f}")

# D: across 0 and below it: 0 -> -5 (sent as 11995) -> +5
info, moves, steps, _ = movement("D to -5", lambda: link.send_motor_angles(angle(-5), angle(3000)))
check("D: at -5 (reported 11995)", info.steps == (11995, 3000) and steps == 5, f"{info.steps}, {steps} steps")
info, moves, steps, _ = movement("D to +5", lambda: link.send_motor_angles(angle(5), angle(3000)))
check("D: at +5 the short way", info.steps == (5, 3000) and steps == 10, f"{info.steps}, {steps} steps")


# E: a circle of 400 points in joint space (both motors, changing ratio and direction)
def circle():
    for i in range(1, 401):
        t = 2 * math.pi * i / 400
        link.send_motor_angles(angle(5 + round(1500 * math.sin(t))), angle(3000 + round(1500 * (1 - math.cos(t)))))


info, moves, steps, duration = movement("E circle 400 points", circle)
check("E: back at the start", info.steps == (5, 3000), str(info.steps))
check("E: one movement", moves == 1, f"{moves}")

# F: 300 one-step points (highest interrupt and message rate per step)
def single_steps():
    for i in range(1, 301):
        link.send_motor_angles(angle(5 + i), angle(3000))


info, moves, steps, duration = movement("F 300 one-step points", single_steps)
# Only 32 one-step blocks are known ahead, so the speed is capped by braking within 32 steps
check("F: not faster than a free move", duration >= trapezoid(300) - first_step_delay(), f"{duration:.3f} s")
check("F: arrives", info.steps == (305, 3000) and steps == 300, f"{info.steps}, {steps}")
check("F: the link kept the queue fed (no stop)", moves == 1, f"{moves} movements")

# G: limits changed at runtime (Set_motion)
info = set_limits(6000, 40000)
check("G: higher limits apply at once", not info.motion_pending)
info, moves, steps, _ = movement("G faster 6000", lambda: link.send_motor_angles(angle(5), angle(3000 + 6000)),
                                 trapezoid(6000, 6000, 40000) - first_step_delay(40000))
check("G: arrives", info.steps == (5, 9000), str(info.steps))

# G2: a lower max velocity while moving: the robot brakes down to it (no stop, no lost steps)
def slow_down_midway():
    link.send_motor_angles(angle(5), angle(3000))
    time.sleep(0.4)
    link.set_motion_limits(1500, 40000)


info, moves, steps, duration = movement("G2 vmax 6000 -> 1500 midway", slow_down_midway)
check("G2: arrives", info.steps == (5, 3000) and steps == 6000, f"{info.steps}, {steps}")
check("G2: one movement", moves == 1, str(moves))
check("G2: slower than at 6000, faster than at 1500",
      trapezoid(6000, 6000, 40000) < duration < trapezoid(6000, 1500, 40000), f"{duration:.3f} s")

# G3: a lower acceleration while moving waits until the motors stop
link.send_motor_angles(angle(5), angle(3000 + 6000))
time.sleep(0.3)
link.set_motion_limits(1500, 5000)
time.sleep(0.1)
info = status()
check("G3: lower acceleration pending while moving", info.moving and info.motion_pending, f"{info.motion}")
info, _ = wait_idle()
info = status()
check("G3: applied once stopped", info.motion == (1500, 5000) and not info.motion_pending, str(info.motion))
info, moves, steps, _ = movement("G3 at 1500/5000", lambda: link.send_motor_angles(angle(5), angle(3000)),
                                 trapezoid(6000, 1500, 5000) - first_step_delay(5000))
check("G3: arrives", info.steps == (5, 3000), str(info.steps))
set_limits(V, A)

d = diag()
print(f"StepGenerator::next(): max {d['next_max']} cycles = {d['next_max'] / 72:.1f} us")
print(f"step interrupt: max {d['isr_max']} cycles = {d['isr_max'] / 72:.1f} us, last {d['isr_last'] / 72:.1f} us; "
      f"at {V:.0f} steps/s the period is {1e6 / V:.0f} us -> load {d['isr_max'] / 72 / (1e6 / V):.1%} worst case")
check("ISR shorter than the min delay 50 us", d["isr_max"] / 72 < 50, f"{d['isr_max'] / 72:.1f} us")
info = link.poll()
print(f"app sent {info.frames_sent} frames, robot replied {info.frames_received}")
link.close()
print("FAILURES:", failures or "none")
sys.exit(1 if failures else 0)
