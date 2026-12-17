# 07 – Open proposals

Only **open** items are listed here. Implemented proposals and answered questions are in
[09_done_proposals.md](09_done_proposals.md).

Set each **Status** to `approved`, `rejected`, `on-hold`, or leave it as `proposed`.
Add constraints under **Your notes**. Then tell me which ones to implement.
Bug IDs (B-xx) refer to [06_current_state.md](06_current_state.md).

---

## Drive the robot

### P-05 Communication layer in `src/communication`
- **Status:** `proposed`
- **Depends on:** P-07 ✅, Q1–Q3 answered (config in place), Q4 leaning to "few points, MCU smooths"; Q5
- **What:**
  - `CanLink`: opens python-can with the interface taken from config.
    `socketcan`/`can0` on the Pi, and the `virtual` bus on Windows, so the whole
    app and its tests run on your PC.
    It does not run `os.system("sudo ip link …")` from the app; that moves to a systemd/
    `ip link` setup note in the docs.
  - `protocol.py`: encode/decode the messages from `MotorCAN.csv` (`Set_motors`, `Req_mcu`,
    `Config_*`), using the bit positions in the CSV, so the CSV stays the single source of truth.
  - `MotorUnits`: radians ↔ steps from `config.motor` (steps/rev × microstepping × gear ratio),
    absolute or relative per `config.can.relative`.
  - Replaces the interim `src/communication/can_handler.py` (ID 0, degree encoding).
  - A background RX listener (`can.Notifier`) that emits Qt signals for `Config_*` replies.
- **Effort:** M
- **Your notes:**

### P-13 Firmware: receive `Set_motors` (outside this app)
- **Status:** `proposed`
- **What:** In `03_SW/2_Firmware`: add a CAN filter, call `HAL_CAN_Start`, and add an RX
  interrupt that decodes `Set_motors` and feeds the targets into the TCurve stepping. Listed
  here because without it P-05/P-06 can't be tested on hardware.
- **Effort:** M
- **Progress (2026-12-17, on request):** CAN layer done: `Core/Inc|Src/can_protocol.*` (CSV
  messages, Intel byte order) and `can_comm.*` (filter IDs 10/15/50, `HAL_CAN_Start`, RX
  interrupt, `Req_mcu` replies); since P-19 the handling lives in `robot_comm`, shared with UART
  and RTT. **Still open:** feeding `Set_motors` targets into the stepping
  (`robot_comm::takeSetMotors` is ready, nothing calls it yet; the `A4988` class can do the steps).
- **Your notes:**

### P-14 Fix CAN IDs in `01_Doc/TECHNICAL_DOCS.md`
- **Status:** `proposed`
- **What:** Replace the wrong hex IDs with the values in [04](04_communication.md#message-matrix-motorcancsv),
  and point that document to these docs for the ControlApp section.
- **Effort:** XS
- **Your notes:**

### P-18 Small clean-ups found by the coverage work
- **Status:** `proposed`
- **What:**
  - Fix B-10: in `CanMotorLink.open`, only show the "SocketCAN only exists on Linux" hint when
    `interface == "socketcan"`; any other `NotImplementedError` becomes
    "Unknown CAN interface 'vritual'". Add a test.
  - Delete the unused `mixins.check_if_point_is_in_both_circles` and
    `mixins.find_circle_intersections` together with `test_mixins.py`'s tests for them.
- **Effort:** XS
- **Your notes:**

---

## Open questions

Answer inline:

- **Q4 – Streaming model:** should the app stream individual points (the MCU's TCurve smooths
  each move), or send whole paths/trajectories later (e.g. for drawing SVGs)?
  - Answer: Thats still open point, but i think i need to send less points due to CAN limitation and do the smooting via TCurve lib in the MCU

## Reminders (your side)

- Measure the real **gear ratio** and put it in `config.yaml → motor.gear_ratio` (currently the
  placeholder 3, see Q1 in [09](09_done_proposals.md#answered-questions)).
