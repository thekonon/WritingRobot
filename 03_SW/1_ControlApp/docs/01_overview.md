# 01 – Overview

## What the app is

The ControlApp is a desktop GUI, written in **Python 3.12 + PySide6 (Qt 6)**. It:

1. Shows the robot (two 2-link arms joined at a pen tip) on a zoomable 2D canvas, in
   millimetres, with the exact reachable area shaded.
2. Lets you move the pen by dragging it, typing X/Y, nudging with the arrow keys, or
   turning the two motor dials. Inverse and forward kinematics keep everything in sync.
3. Sends the motor angles when connected, at most 50 frames/s, over **CAN**, **UART** or **RTT
   (ST-Link)**. UART and RTT already use the `MotorCAN.csv` protocol (absolute steps); CAN still
   uses the **interim** format (ID 0, degrees) until P-05. See [04](04_communication.md).

## System context

```mermaid
flowchart LR
    subgraph RPi["Raspberry Pi 4 (Linux)"]
        APP["ControlApp<br/>(this project)"]
        SC["SocketCAN can0<br/>125 kbit/s"]
        APP -- python-can --> SC
    end
    SC -- MCP2515 SPI-CAN --> BUS(("CAN bus"))
    BUS --> MCU["STM32F103 Bluepill<br/>03_SW/2_Firmware"]
    MCU -- STEP/DIR --> D1["A4988 driver M1"] --> M1(("Motor 1<br/>left, at (0,0)"))
    MCU -- STEP/DIR --> D2["A4988 driver M2"] --> M2(("Motor 2<br/>right, at (l5,0)"))
    TC["3_TCurveLib<br/>(motion profile, C++)"] -. used by .-> MCU
```

| Piece | Where | Relevance to the app |
|-------|-------|----------------------|
| Firmware | `03_SW/2_Firmware` | CAN at 125 kbit/s, plus UART (USART2) and RTT links that bypass CAN; all decode the `MotorCAN.csv` messages and answer `Req_mcu`. Received targets don't drive the motors yet (P-13). |
| T-curve lib | `03_SW/3_TCurveLib` | Motion profile generator used on the MCU. The plan is to send fewer points and let it smooth the motion (Q4). |
| Repo-level tech docs | `01_Doc/TECHNICAL_DOCS.md` | Generated earlier. Its CAN section has wrong hex IDs (see [04_communication.md](04_communication.md#known-discrepancies), P-14). |

## Running it

```powershell
# from 03_SW/1_ControlApp
python -m venv .venv
.venv\Scripts\activate              # Linux: source .venv/bin/activate
pip install -r requirements.txt     # runtime: PySide6, python-can, PyYAML, pyserial (also on the Raspberry Pi)
pip install -r requirements-dev.txt # + pytest, black, flake8, mypy
python main.py
```

## Configuration: `03_SW/0_Settings/settings.yaml`

All settings of the robot live in **one file shared with the firmware**:
`03_SW/0_Settings/settings.yaml` (see `0_Settings/README.md`). The app reads it at start
(`python main.py --config other.yaml` picks another file). Every key is optional. A missing file
or a missing key falls back to the defaults in `src/config.py`. An unknown key or a wrong
value stops the app with a clear `ValueError`, so typos are caught. The firmware gets the values
it needs through the generated `0_Settings/settings.h` (`python 0_Settings/generate.py` after a
change; a test fails while it is stale).

| Section | Keys | Used by |
|---------|------|---------|
| `app` | `title`, `width`, `height`, `theme` (`dark`/`light`) | main window. These are first-start defaults: the last theme and window geometry are remembered (QSettings). |
| `robot` | `lengths` (l1..l5 mm), `initial_position` (mm) | `Robot` |
| `motor` | `steps_per_rev` (200), `microstepping` (16), `gear_ratio` (**3.75, still to be measured**), `invert` (left, right) | `MotorUnits` angle ↔ steps for the UART/RTT links (12000 steps per arm turn); firmware: same steps per turn, motor direction |
| `motion` | `max_velocity` (3000 steps/s), `acceleration` (20000 steps/s²), `max_speed_jump` (200 steps/s), `queue_size` (32) | firmware motion planner, per motor (see [04](04_communication.md#firmware-motion)); max velocity and acceleration are only the start values, the *Robot speed* card changes them at runtime |
| `connection` | `link`: `can` \| `serial` \| `rtt` | link selected at start; switch it in the Connection card |
| `can` | `interface`, `channel`, `bitrate`, `relative` (false = absolute steps) | `CanMotorLink` → `CANCommunicationHandler` (`relative` is reserved for P-05). Use `interface: virtual` to try Connect on Windows. |
| `serial` | `port` (`COM3`), `baudrate` (115200) | `SerialMotorLink` (USB-UART adapter on USART2) |
| `rtt` | `host` (127.0.0.1), `port` (9090) | `RttMotorLink` (OpenOCD's RTT server) |

Angle 0 of each motor means its arm points along the +X axis. There is no homing yet.

### Using the GUI

The window has the **canvas** on the left and a **sidebar** on the right (Connection, Pen
position, Motors, Motion, Drawing). The status bar shows the pen, the motor angles, the cursor and the zoom.

| Action | How |
|--------|-----|
| Move the pen | **Left-drag** anywhere. Grab the pen tip to move it without a jump. |
| Out of reach | The pen slides along the edge of the reachable area. A red ✖ shows where you aimed. |
| Exact position | Type X / Y in *Pen position* and press Enter. An unreachable value flashes red. |
| Nudge | Arrow keys: 1 mm, Shift: 10 mm, Alt: 0.1 mm (canvas focused) |
| Turn a motor | Drag a dial, use the wheel / arrow keys (0.5°, Shift 5°), or type the angle. A pose outside the elbows-out mode flashes red. |
| Pan / zoom / fit | Right- or middle-drag, or Space + drag / wheel (around the cursor), `+` `-` / **F**, or right double-click |
| Ink trail | *Ink trail* switch or **I**: the pen draws while it moves. **Ctrl+E** clears it. |
| Drag smoothing | *Motion → Drag smoothing* slider (0 = off, default 30 %). The pen glides after the mouse instead of copying every jitter. |
| Record | *● Record* or **R** starts/stops recording every pen move and ink change (from any input). |
| Replay | *▶ Play* or **P**. Speed 0.5× / 1× / 2× / 4×, *Loop* switch. Any manual move stops the replay. |
| Save / open a take | *Save…* / *Open…* or **Ctrl+S** / **Ctrl+O**, as `*.motion.json` (default folder `recordings/`). |
| Recorded path | *Drawing → Recorded path* shows the take as a ghost (solid = ink, dotted = pen-up travel). |
| Robot speed | *Robot speed* card: max speed (steps/s) and acceleration (steps/s²) of each motor, with the arm's °/s below. Sent on Enter and on every Connect; a lower acceleration applies once the robot stops. |
| Theme | ☀/☾ button or **Ctrl+T** |
| Connect | *Connect* opens the bus from `settings.yaml → can`. Errors are shown in the card. |

What you see on the canvas:
- shaded area: where the pen can reach (exact, see [03](03_kinematics.md#workspace))
- dashed curve: the singularity (the upper links are aligned)
- teal / orange: the arms of motor 1 / motor 2, with arcs and labels for φ1 / φ3

## Running the tests

```powershell
.venv\Scripts\python -m pytest -q
```

On 2026-12-17: **178 passed, 100 % line coverage** (including headless GUI tests). Details
are in [05_testing.md](05_testing.md).

## Logging

`src/logger.py` provides one shared logger named `RobotGUI`:
- console: level INFO and above, with timestamp
- file `logs/log.log` inside the project folder: level ERROR and above. It is created on the
  first error, and `logs/` is git-ignored.

## Regenerating the CAN table

After editing `src/datamatrix/MotorCAN.csv`:

```powershell
python src/datamatrix/create_c_file.py
```

A test fails if `data.c` no longer matches the CSV.
