# 04 – Communication (CAN, UART, RTT)

## Status at a glance

| Layer | State |
|-------|-------|
| Protocol definition | `src/datamatrix/MotorCAN.csv`: validated by the generator. `Value Range` = **maximum value** (Q5). Byte order: Intel (firmware assumption, see below). |
| Links | Picked in the **Connection** card: **CAN**, **UART** or **RTT (ST-Link)**; start value `settings.yaml → connection.link`. The pose is sampled at most every 20 ms; over UART/RTT every sample is a point of the path and waits in order until the robot has room ([flow control](#flow-control-status_queue)). |
| App → CAN | `CanMotorLink` → `src/communication/can_handler.py`. Still the **interim** format: ID 0 and degrees (P-05). |
| App → UART / RTT | `SerialMotorLink` / `RttMotorLink` (`src/gui/motor_link.py`): the CSV `Set_motors` (ID 10) with **absolute steps** (`MotorUnits`), wrapped in a [stream frame](#uart-and-rtt-links-bypassing-can) (P-19). |
| Firmware | `robot_comm` handles the CSV messages for all links: `can_comm` (CAN RX/TX), `StreamComm` over `Uart2` and `Rtt`. Receives `Set_motors`, `Set_stepps`, `Set_motion`, `Req_mcu` and answers with `Config_*` and `Status_queue`. `Set_motors` go into a look-ahead motion queue (P-20, see [Firmware motion](#firmware-motion)). Ignores the interim ID 0. |

So over **UART or RTT** the app and the firmware already speak the same protocol; over CAN the app
still sends the interim format. Next: P-05 (CAN on the CSV protocol, RX of `Config_*` replies).

## Physical / link settings

- Raspberry Pi: MCP2515 → SocketCAN interface `can0`, bitrate **125 kbit/s**.
- STM32: 72 MHz SYSCLK, APB1 36 MHz, prescaler 16, 1+15+2 tq. That also gives **125 kbit/s** ✔.
- Standard 11-bit IDs.
- App settings: `0_Settings/settings.yaml → can` (`interface`, `channel`, `bitrate`, `relative`).

## UART and RTT links (bypassing CAN)

Both carry the **same messages and payloads** as CAN. A byte stream has no frames of its own,
so each message gets a small wrapper (`src/communication/stream_protocol.py` ↔ firmware
`Core/Src/stream_frame.cpp`):

| Byte | Content |
|------|---------|
| 0 | `0xA5` start of frame |
| 1–2 | CAN ID, little-endian (10 = `Set_motors`) |
| 3 | DLC, 0–8 |
| 4… | payload, exactly the CAN payload |
| last | CRC-8 (poly 0x07, init 0) over bytes 1 … 3+DLC |

Example, `Set_motors` 1000 / −200 steps: `A5 0A 00 08 E8 03 00 00 38 FF FF FF E2`. The parser
skips bytes until a start byte and drops frames with a bad length or CRC.

| Link | Hardware | App setting | How to start |
|------|----------|-------------|--------------|
| **UART** | USART2 of the Blue Pill: **A2 = TX, A3 = RX**, `serial.baudrate` (115200) 8N1. A 3.3 V USB-UART adapter (CP2102/CH340/FTDI): adapter RX ← A2, adapter TX → A3, GND–GND. Not wired on the PCB: solder or clip to the Blue Pill pins. | `serial.port` (`COM3`, `/dev/ttyUSB0`), `serial.baudrate` | pick **UART**, Connect |
| **RTT** | The ST-Link on the 4-pin SWD header, no extra wires. OpenOCD reads/writes the firmware's RTT buffers in RAM while it runs. | `rtt.host`, `rtt.port` (9090) | in `2_Firmware`: `openocd -f openocd.cfg -f rtt_server.cfg`, then pick **RTT**, Connect |

Notes:
- Only one program can use the ST-Link: stop any debug session before starting the RTT server.
- The board's `J6 TX/RX` header is **not** a UART: it carries the CAN controller pins PA12/PA11.
  USART1 (PA9/PA10) is not usable either, because PA10 drives `ENABLE_STEPPERS`.
- Over UART/RTT the app reads the replies (`Config_*`, `Status_queue`); over CAN that is part of P-05.

## Firmware motion

`Set_motors` → `robot_comm` (keeps them in order) → **`motion::Planner`** (look-ahead queue of
`motion.queue_size` = 32 moves) → **`motion::StepGenerator`** (constant acceleration) → TIM2
interrupt with a **variable period** → `A4988` STEP/DIR pins.

- **Units:** `Set_motors` targets are **absolute microsteps**, 0 = arm along +X, **12000 per arm
  turn** (200 × 16 × gear ratio 3.75, from `0_Settings/settings.yaml → motor`).
- **One move per point:** each `Set_motors` becomes a block: the steps both motors make from the
  previous target. The motor with more steps leads; the other steps in proportion (Bresenham), so
  both start and arrive together.
- **Limits** (`settings.yaml → motion`, per motor, in microsteps):

  | Key | Value | Meaning |
  |---|---|---|
  | `max_velocity` | 3000 steps/s | 90 °/s at the arm, ~56 rpm at the motor |
  | `acceleration` | 20000 steps/s² | also for braking; 0 → full speed in 0.15 s (225 steps) |
  | `max_speed_jump` | 200 steps/s | speed change a motor may take at once at a corner |

- **Changing the limits at runtime (P-21):** the GUI's *Robot speed* card sends `Set_motion`
  (max velocity, acceleration; `max_speed_jump` stays from `settings.yaml`), and again on every
  Connect, so a reset robot gets the GUI's values. `settings.yaml → motion` gives the start values.
  The firmware answers with `Config_motion`:
  - **higher limits, or a lower max velocity:** applied at once, also while moving. The queued
    moves are replanned (speeds only go up, so no lock against the interrupt is needed); with a
    lower max velocity the motors brake down to it with the current acceleration.
  - **a lower acceleration while moving:** *pending*. The moves already planned might no longer
    brake in time, so the firmware takes no new `Set_motors` (`Status_queue` reports 0 free) until
    the queue has run out, then applies it. The robot line shows *new ones when stopped*.
  - out of range (0, or max velocity over 16 000): ignored and counted as an error.

- **Look-ahead:** for every queued block the planner keeps the speed it may *end* with: no faster
  than the corner to the next block allows (each motor's speed may jump by at most
  `max_speed_jump`: straight on = full speed, a reversal = 100 steps/s, a right angle = 200 steps/s),
  and no faster than the following blocks can still brake from. The **newest block always ends at
  rest**, so the robot can stop when no more points come.
- **Per step** the generator accelerates if it can still brake in time, cruises at `max_velocity`,
  or brakes with constant deceleration. With v'² = v² ± 2a per step, a step takes exactly
  2 / (v + v'). So towards a far point the motors keep their speed through the points in between,
  and before a close or the last point they start braking early enough. A point that arrives while
  they already brake for the end of the queue lets them speed up again.
- **Integer maths in the interrupt:** the Cortex-M3 has a hardware divider but no FPU. The float
  version took up to 56 µs per step on the board; now speeds are kept as 4v and (4v)² (exact), the
  square root is a Newton step from the previous speed and the delay is 8 000 000 / (4v + 4v') µs:
  **8.4 µs** per step at most, the whole interrupt **12.9 µs** (3.9 % load at 3000 steps/s).
  Because (4v)² must fit 32 bits, `max_velocity` is capped at 16 000 steps/s. The planner (main
  loop) still uses float.
- **Short points limit the speed:** the robot only knows the queued 32 moves ahead and must be able
  to stop within them. With 1-step points that is √(2·a·32) ≈ 1100 steps/s; with the app's usual
  points (tens of steps) it doesn't matter.
- **Timer:** TIM2 counts at 1 MHz; the interrupt raises STEP for the step that is due, plans the next
  one and writes its delay to ARR (no preload, so it applies to the running period), then lowers STEP
  (≥ 2 µs pulse) and sets DIR for the next step. Delays are whole µs, rounded up, so a motor is never
  faster than planned (cruise 334 µs = 2994 steps/s). Idle: it looks for work every 1 ms.
- **Shortest way across 0:** the app sends angles wrapped to one turn (0 … 11999). The firmware
  (`motion::nearestTarget`, `Core/Src/motion_wrap.cpp`) takes the equivalent target nearest to the
  previous one, so at step 5 a request for 11995 (= −5) moves −10 steps, not +11990. The step
  counters go below 0 and past a full turn; `Config_cur_step` reports them wrapped to 0 … 11999.
- **No homing:** the first `Set_motors` after an MCU reset only *sets* the step counters. Put the
  arms in the pose the app shows, then press Connect (the app sends that pose at once).
- A motor turning the wrong way: flip `motor.invert` in `settings.yaml`, regenerate, reflash.
- **Tests** (PC, Unity, `03_SW/2_Firmware/test`, 70 tests): `planner_tests` (trapezoid and
  triangle timing against the formulas, constant acceleration, full speed through far points,
  braking in time for close ones, corners, follower motor, random path within the limits, integer
  limits and overflow, runtime limits), `comm_tests` (queue, `Status_queue`, `Set_motion`), `protocol_tests` (CAN payloads,
  stream frames, a whole UART/RTT link, bytes pinned to the app's), `motion_tests` (shortest way
  across 0, `A4988`).

  ```
  cd 03_SW/2_Firmware/test
  cmake -S . -B build -G "MinGW Makefiles" && cmake --build build && ctest --test-dir build
  ```
- **Hardware test** (`2_Firmware/test/hardware_test.py`, board on the ST-Link, motors may be
  unplugged): resets the board, drives it over RTT with the app's link and reads the firmware's
  `stepDiag` (DWT cycle counts of the step interrupt) through OpenOCD's telnet port. Flash the
  current build first, then from `1_ControlApp`: `.venv/Scripts/python ../2_Firmware/test/hardware_test.py`.

  | Case | Result on the board (2026-12-17) |
  |---|---|
  | one 6000-step move | 2.1440 s first to last step; formula 2.1400 s + 3.7 ms from rounding delays up |
  | the same as 100 points (3 × the queue) | 2.1440 s, one movement: flow control kept the queue fed, full speed through the points |
  | there and back (reversal) | 2.286 s, no stop at the turn |
  | across 0: 0 → −5 → +5 | 5 and 10 steps, reported 11995 and 5 |
  | circle of 400 points | one movement, 3.16 s, back at the start |
  | 300 one-step points | one movement (the queue never ran dry) |
  | limits 6000 steps/s, 40000 steps/s² (`Set_motion`) | 6000 steps in 1.1451 s (formula 1.1429 s) |
  | max velocity 6000 → 1500 while moving | brakes down, one movement, no lost steps, 2.95 s |
  | acceleration 40000 → 5000 while moving | pending until the stop, then applied: 4.2822 s (formula 4.2800 s) |
  | interrupt | `next()` ≤ 8.6 µs, interrupt ≤ 12.9 µs, no late periods |
- **`stepDiag`** (global in `main.cpp`, read with `mdw <address> 8` in OpenOCD's telnet): longest and
  last interrupt, steps, late periods (a planned delay already over: the timer is then restarted at
  once instead of running up to 65 ms), first/last step cycle of the movement, movements from rest,
  longest `next()`.

### Flow control (`Status_queue`)

The firmware buffers moves for the look-ahead, so the app must not send faster than the robot
draws. The firmware answers **every `Set_motors`** with `Status_queue` (ID 104): free slots,
queue size, how many `Set_motors` it has received (16-bit counter) and whether the motors run.

The app (`StreamMotorLink`) counts the `Set_motors` it sent and may send
`free_slots − (sent − received)` more (the difference counts the ones still on their way). The
robot counts since *its* reset, so the app takes over the robot's count from the first
`Status_queue` after Connect (found on the board: after a reconnect the app started at 0 and
never sent again). Points
that don't fit wait in the app, in order; `poll()` sends them as room appears, and asks with
`Req_mcu` bit 4 while it waits (again after 0.2 s if the answer gets lost). While points wait, the
view model polls every 20 ms. A point with the same step targets as the previous one is not sent.
Over 20 000 waiting points (the robot is far behind) new ones are dropped with a warning in the log.
The interim CAN link has no flow control yet (P-05).

### Debugging a link

- **Connection card, robot line:** on Connect the app asks for everything (`Req_mcu` all flags),
  then for the step counters, the queue and the motion limits with every keep-alive, and shows the answers: *Robot answers · sent N ·
  received M* plus firmware version, microstepping and step counters, the limits in use: *limits
  3000 steps/s · 20000 steps/s²*, and the motion queue: *queue 12/32 · 7 waiting in the app · moving*. Red *No answer from the robot
  yet* means frames go out but nothing comes back; red *Robot silent for N s* means it stopped.
- **RTT polling:** `rtt_server.cfg` sets `rtt polling_interval 5` (OpenOCD's default 100 ms made the
  queue run dry with short points).
- **RTT starts OpenOCD by itself** (`rtt.start_server: true`): when nothing listens on `rtt.port`,
  Connect runs `openocd -f openocd.cfg -f rtt_server.cfg` in `rtt.firmware_dir` and stops it on
  Disconnect. OpenOCD is found via `rtt.openocd`, then PATH, then the xPack install. Its output is in
  `logs/openocd.log`; if it fails, its `Error` lines appear in the Connection card. While the app
  holds the ST-Link, VS Code can't flash: disconnect first.
- **`logs/log.log`** now also records Connect / Disconnect, the robot's firmware version and the
  OpenOCD start (INFO). The test suite logs into a temporary folder instead.

### Status LED (PC13)

| Pattern (repeats every second) | Meaning |
|---|---|
| slow blink (0.5 s on, 0.5 s off) | firmware runs, no PC link |
| **double flash** | **UART** link: a valid frame arrived within the last 1.5 s |
| triple flash | RTT link (ST-Link) |

While connected over UART/RTT the app sends a keep-alive every 0.5 s (`Req_mcu` asking for
`Config_cur_step`), so the pattern also holds while the pen rests. Frames with a bad CRC don't count, so a wrong baud rate or swapped TX/RX keeps the slow blink.

## Message matrix (`MotorCAN.csv`)

IDs below are **decimal**, as in the CSV.

| Message | ID | Dir | Signals (bits @ start bit) | Purpose |
|---------|----|-----|----------------------------|---------|
| `Set_motors` | **10** (0x0A) | App → MCU | Motor_1 32@0, Motor_2 32@32 | Target step of each motor, **absolute** by default (`can.relative: false`) |
| `Set_stepps` | **15** (0x0F) | App → MCU | Motor_1 14@0 | Set the current step without moving |
| `Set_motion` | **20** (0x14) | App → MCU | Max_velocity 16@0 [steps/s], Acceleration 24@16 [steps/s²] | Motion limits of each motor at runtime (P-21); answered with `Config_motion` |
| `Req_mcu` | **50** (0x32) | App → MCU | Microsteps 1@0, Cur_steps 1@1, Lengths 1@2, Firmware 1@3, Queue 1@4, Motion 1@5 | Ask the MCU to broadcast config / queue status / limits |
| `Config_steps` | **100** (0x64) | MCU → App | Microstepping_M1 3@0, _M2 3@3 | A4988 microstepping as **log2 of the divisor**: 0 = full, 1 = ½, 2 = ¼, 3 = ⅛, 4 = 1/16 (max 4, initial 4) |
| `Config_cur_step` | **101** (0x65) | MCU → App | Motor_1_cur_step 14@0, Motor_2 14@14 | Current step counters |
| `Config_lengths` | **102** (0x66) | MCU → App | Length_1..5, 12 bits each @0,12,24,36,48 | Arm lengths [mm] |
| `Config_firmware` | **103** (0x67) | MCU → App | Major 8@0, Minor 8@8 | Firmware version (0.2 since P-20, 0.3 since P-21) |
| `Status_queue` | **104** (0x68) | MCU → App | Free_slots 8@0, Queue_size 8@8, Received 16@16, Moving 1@32 | Motion queue, for [flow control](#flow-control-status_queue); also the answer to every `Set_motors` |
| `Config_motion` | **105** (0x69) | MCU → App | Max_velocity 16@0, Acceleration 24@16, Pending 1@40 | Limits in use, or waiting for the motors to stop (Pending); the answer to every `Set_motion` |

Not defined in the CSV: byte order (Intel/little-endian vs Motorola) and the signedness of
`Set_motors`. The step ↔ angle relation is given by `settings.yaml → motor`.

**Firmware assumption (must match P-05):** Intel / little-endian. Start bit *n* is bit *n* % 8 of
byte *n* / 8, so `int.from_bytes(data, "little") >> start` reads a signal. `Set_motors` is decoded
as unsigned 32-bit, as the CSV range says. MCU → App values above the CSV maximum are clamped.

### Validation (generator)

`create_c_file.py` rejects a row, naming its file and line number, when:
- it doesn't have exactly 10 columns, or a number doesn't parse
- the length is outside 1..64, or start bit + length > 64
- the value range (the **maximum value**) is above 2^length − 1, or the initial value is outside 0..max
- the ID is not a standard 11-bit ID (> 0x7FF)

### Known discrepancies

1. ~~`Set_stepps` 65 bits~~ → fixed to 14 bits (P-07).
2. ~~`Set_motors` range 2³²~~ → 2³²−1, and **all rows now use max-value semantics** (Q5):
   16384 → 16383, 4096 → 4095, 2 → 1. Microstepping is now encoded as log2 (max 4, initial 4);
   the old 3-bit field with initial value 8 couldn't hold its own default.
3. `Config_cur_step` allows 14 bits (0–16383), while `Set_motors` targets are 32 bits.
4. `01_Doc/TECHNICAL_DOCS.md` gives wrong hex IDs (e.g. `Set_motors` = 0x28, `Req_mcu` = 0x64).
   The correct values are in the table above (P-14).
5. The interim sender uses **ID 0** with 2 × 4 bytes of *degrees*, not steps on ID 10.

## Interim implementation (`src/communication`)

Ported from the legacy `gui/control` in P-01, with B-05 fixed. P-05 replaces it.

- `CANCommunicationHandler(config: CanConfig)`
  - `init_communication()`: for `socketcan`, runs
    `sudo ip link set <channel> up type can bitrate <bitrate>` (Linux only, `NotImplementedError`
    on Windows), then opens `can.interface.Bus`. With `interface: virtual` it works on any OS.
  - `send_data("MotorDataFrame")` raises `ValueError` unless connected.
  - `end_communication()` shuts the bus down (and brings the socketcan link down).
  - `is_connected` property.
- `MotorDataFrame(total_motors=1|2, msg_id=0)`: 4 bytes per motor. Motor 0 → bytes 0–3,
  motor 1 → bytes 4–7. Wrong sizes and indices raise `ValueError`.
- `Calculations` (`encoding.py`):
  - `value_to_hex_2(deg)`: wraps the value to [0, 360) and returns
    `[int_hi, int_lo, frac4_hi, frac4_lo]`. This is the current format.
  - `value_to_hex(deg)`: the old sign+int+2-digit format.
  - `map_value`/`map_to_data`: identity mapping 0–360 → 0–360, then `value_to_hex_2`.

## Generator `create_c_file.py`

```powershell
python src/datamatrix/create_c_file.py     # works from any working directory
```

It reads `MotorCAN.csv` (next to the script) and writes `data.c`: `#include <stdint.h>`, a
`struct Config` and a `config_table[]`. Struct fields changed in P-07:
- `id` is `uint16_t`, so it can hold all 11-bit IDs.
- `max_value` and `value` are `uint32_t`, so they can hold 2³²−1.
- `source` is `char[11]`. `"Controller"` plus its terminator didn't fit in the old `char[10]`.

`test_datamatrix.py` fails if `data.c` is out of date.
