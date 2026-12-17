# 01 – Overview

## What the app is

The ControlApp is a desktop GUI, written in **Python 3.12 + PySide6 (Qt 6)**. It:

1. Shows the robot (two 2-link arms joined at a pen tip) on a 2D canvas, in millimetres.
2. Lets you move the pen tip with the mouse. Inverse kinematics computes the arm angles,
   and the robot is redrawn.
3. *(planned, not wired up yet)* Sends the motor targets to the STM32 board over CAN.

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
| T-curve lib | `03_SW/3_TCurveLib` | Motion profile generator used on the MCU. It is not used by this app. |
| Repo-level tech docs | `01_Doc/TECHNICAL_DOCS.md` | Generated earlier. Its CAN section has wrong hex IDs (see [04_communication.md](04_communication.md#known-discrepancies)). |

## Running it

```powershell
# from 03_SW/1_ControlApp
python -m venv .venv
.venv\Scripts\activate          # Linux: source .venv/bin/activate
pip install -r requirements.txt # note: contains pywin32 (Windows-only), see P-08
python main.py
```

`main.py` starts the **`src`** application (`RobotGUI`). The older **`gui`** application
(`gui/main_window.py`, class `MainWindow`) still exists. No entry point launches it; only
tests import it. See [02_structure.md](02_structure.md#two-parallel-applications).

### Using the GUI (current behaviour)

- **Left-click once** on the canvas to start *follow mode*. The pen tip follows the mouse.
  **Left-click again** to stop. It is a toggle, not click-and-drag.
- The dashed circles are the reach limits of each arm (`l1+l2` around motor 1,
  `l3+l4` around motor 2). The solid circles are the paths of the two elbows.
- If the mouse leaves the reachable area, `Robot.set_end_point` raises `ValueError`. The
  traceback is printed, and the robot's stored end point is then wrong (bug B-01 in
  [06_current_state.md](06_current_state.md)).
- The **Connect / Disconnect** buttons and the **Left / Right knobs** do nothing yet.

## Running the tests

```powershell
.venv\Scripts\python -m pytest -q
```

On 2026-12-17: **39 passed**. Details are in [05_testing.md](05_testing.md).

## Logging

`src/logger.py` provides one shared logger named `RobotGUI`:
- console: level INFO and above, with timestamp
- file `log.log` in the **current working directory**: level ERROR and above (git-ignored)
