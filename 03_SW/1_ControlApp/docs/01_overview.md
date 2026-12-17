# 01 – Overview

## What the app is

The ControlApp is a desktop GUI, written in **Python 3.12 + PySide6 (Qt 6)**. It:

1. Shows the robot (two 2-link arms joined at a pen tip) on a 2D canvas, in millimetres.
2. Lets you move the pen tip with the mouse. Inverse kinematics computes the arm angles,
   and the robot is redrawn.
3. *(planned: P-05/P-06)* Sends the motor targets to the STM32 board over CAN. A CAN
   handler exists in `src/communication`, but the GUI does not use it yet.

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
| Firmware | `03_SW/2_Firmware` | Initializes CAN at 125 kbit/s (72 MHz / APB1 36 MHz, prescaler 16, 18 tq). It does **not** start CAN or receive messages yet (no `HAL_CAN_Start`/RX handling). Today it only runs a T-curve stepping demo. |
| T-curve lib | `03_SW/3_TCurveLib` | Motion profile generator used on the MCU. The plan is to send fewer points and let it smooth the motion (Q4). |
| Repo-level tech docs | `01_Doc/TECHNICAL_DOCS.md` | Generated earlier. Its CAN section has wrong hex IDs (see [04_communication.md](04_communication.md#known-discrepancies), P-14). |

## Running it

```powershell
# from 03_SW/1_ControlApp
python -m venv .venv
.venv\Scripts\activate              # Linux: source .venv/bin/activate
pip install -r requirements.txt     # runtime only (also works on the Raspberry Pi)
pip install -r requirements-dev.txt # + pytest, black, flake8, mypy
python main.py
```

## Configuration: `config.yaml`

The settings live in `config.yaml` next to `main.py`. Every key is optional. A missing file
or a missing key falls back to the defaults in `src/config.py`. An unknown key or a wrong
value stops the app with a clear `ValueError`, so typos are caught.

| Section | Keys | Used by |
|---------|------|---------|
| `app` | `title`, `width`, `height` | main window |
| `robot` | `lengths` (l1..l5 mm), `initial_position` (mm) | `Robot` |
| `motor` | `steps_per_rev` (200), `microstepping` (16), `gear_ratio` (**3, placeholder: measure it**) | nothing yet (P-05 angle ↔ step conversion) |
| `can` | `interface`, `channel`, `bitrate`, `relative` (false = absolute steps) | `CANCommunicationHandler` (`relative` is reserved for P-05) |

Angle 0 of each motor means its arm points along the +X axis. There is no homing yet.

### Using the GUI (current behaviour)

- **Left-click once** on the canvas to start *follow mode*. The pen tip follows the mouse.
  **Left-click again** to stop. It is a toggle, not click-and-drag (P-11 is still open).
- If the mouse is out of reach, the robot **keeps its last valid pose**, and a **red ✖**
  marks the mouse position.
- Dashed circles: the reach limits of each arm (`l1+l2` around motor 1, `l3+l4` around
  motor 2). Solid black circles: the paths of the two elbows. Red curve: the singular
  boundary, where l2 and l4 are collinear (see [03_kinematics.md](03_kinematics.md#workspace)).
- The **Connect / Disconnect** buttons and the **Left / Right knobs** do nothing yet (P-06).

## Running the tests

```powershell
.venv\Scripts\python -m pytest -q
```

On 2026-12-17: **63 passed, 2 xfailed** (the expected failures document bug B-08). Details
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
