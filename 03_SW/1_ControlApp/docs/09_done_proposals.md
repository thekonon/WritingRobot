# 09 – Done proposals

Archive of implemented proposals and answered questions, in ID order. Each entry keeps its
original text plus a **Result** line. What changed when is in [CHANGELOG.md](CHANGELOG.md);
open items live in [07_proposals.md](07_proposals.md).

| ID | Title | Done |
|----|-------|------|
| P-01 | Retire the legacy `gui/` package | 2026-12-17 |
| P-02 | Make `set_end_point` atomic and handle unreachable points in the GUI | 2026-12-17 |
| P-03 | Remove the angle snap, normalise with 2π | 2026-12-17 |
| P-04 | Single robot configuration source | 2026-12-17 |
| P-06 | Wire the control panel | 2026-12-17 |
| P-07 | Make the CAN matrix generator a proper script and fix the CSV | 2026-12-17 |
| P-08 | Clean up dependencies and project config | 2026-12-17 |
| P-09 | GUI tidy-up | 2026-12-17 |
| P-10 | Fill test gaps for `src` | 2026-12-17 |
| P-11 | Canvas usability | 2026-12-17 |
| P-12 | Correct workspace boundary | 2026-12-17 |
| P-15 | Make FK and IK agree on the assembly mode (B-08) | 2026-12-17 |
| P-16 | Drag smoothing | 2026-12-17 |
| P-17 | Record and replay pen motion | 2026-12-17 |

---

### P-01 Retire the legacy `gui/` package
- **Status:** `done`
- **What:**
  1. Port into `src/`: the CAN handler (→ `src/communication/`, see P-05), the
     angle/step encoders, and `MotorDial` (→ `src/gui/motor_dial.py`, which is empty today).
  2. Port the meaningful legacy tests (encoders). Drop `test_calculations.py`, since it duplicates `test_robot.py`.
  3. Delete `gui/`, except `gui/mechanics/Scheme/Main_scheme.dft`, which moves to
     `docs/mechanics/` or `01_Doc`.
  4. Remove the scratch files (`temp.py`, `mechanics/test.py`, `mechanics/drawer.py`).
- **Why:** one codebase, one set of constants, half the confusion.
- **Effort:** M
- **Your notes:**
- **Result:** Done 2026-12-17. `gui/` deleted. The CAN handler (B-05 fixed, settings from config) and encoders went to `src/communication/`, `MotorDial` to `src/gui/motor_dial.py`, and the .dft to `docs/mechanics/`. The CAN handler was ported as-is apart from the bug fix (still ID 0, degrees); P-05 replaces it.

### P-02 Make `set_end_point` atomic and handle unreachable points in the GUI
- **Status:** `done`
- **Fixes:** B-01, B-04
- **What:** Compute the IK into local variables first, and only then commit `_r_m` and the
  angles. In `DrawingWidget`, catch `ValueError` and keep the last valid pose. Optionally
  show the pen tip in red, or a status-bar message, while the mouse is out of reach.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. `_solve()` computes the pose without touching state, and `set_end_point` commits on success only. Out of reach: the last pose is kept and a red ✖ marks the mouse.

### P-03 Remove the angle snap, normalise with 2π
- **Status:** `done`
- **Fixes:** B-02, B-03
- **What:** Remove the `abs(angle) > 0.05` snap and use `% math.tau`. The current expected
  values in `test_robot.py` are approximate (±4 %), so they should still pass. Add a test
  that the left and right tips match to within 1e-6 mm.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. Snap removed, `% math.tau`, and values a rounding error below 2π become 0. Tip-closure test on a 5 mm grid.

### P-04 Single robot configuration source
- **Status:** `done`
- **What:** One `RobotConfig` (frozen dataclass: lengths, start point, and later
  steps/rev and microstepping). Option A: keep it in `src/constants.py`. Option B: load it
  from a `config.yaml` next to `main.py`, with fallback to the defaults. The GUI uses
  `appSettings` for the window size. `Robot` takes a config instead of mutating
  `self.settings.LENGTHS`.
- **Decision needed:** B
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17 (option B). `config.yaml` + `src/config.py`. It also includes your Q1–Q3 answers: `motor.gear_ratio: 3` (placeholder), `can.relative: false`.

### P-06 Wire the control panel
- **Status:** `done`
- **Depends on:** P-01
- **What:** Connect/Disconnect → `CanLink` open/close, with a connection indicator. Motor knobs
  (0–360°, wrapping) → `Robot.set_motor_angles` (FK) → redraw. Every pose change, whether from
  the mouse or a knob, goes through one `on_pose_changed` path that updates the drawing,
  the knobs, and the CAN send. CAN sends are rate-limited (e.g. ≤ 50 Hz) so mouse
  moves don't flood the bus.
- **Effort:** M
- **Your notes:**
- **Result:** Done 2026-12-17 as part of the GUI rework: Connect/Disconnect with status dot and error text, dials + angle inputs → FK, one `poseChanged` path for all views, sends throttled to ≤ 50 Hz. Uses the interim CAN format until P-05.

### P-07 Make the CAN matrix generator a proper script and fix the CSV
- **Status:** `done`
- **Fixes:** B-07, CSV discrepancies 1–2 in [04](04_communication.md#known-discrepancies)
- **What:** Add a `__main__` guard and paths relative to the script file. Raise an error on
  bad rows instead of skipping them silently. Set `Set_stepps` length 65 → 14 (or tell me
  the intended width) and the range 2³² → 2³²−1.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. CSV fixed, generator validates rows (with line numbers) and runs as a script. Also: struct `id` → uint16_t, `max_value`/`value` → uint32_t, `source` → char[11] ("Controller" overflowed char[10]). See Q5 about the Value Range meaning.

### P-08 Clean up dependencies and project config
- **Status:** `done`
- **What:**
  - Convert `requirements.txt` to UTF-8 and keep only runtime deps:
    `PySide6`, `pyqtgraph`, `numpy`, `python-can`.
  - Add `requirements-dev.txt` with `pytest`, `black`, `flake8`, `mypy`.
  - Drop `pywin32`, `scipy`, `matplotlib`, `PyYAML`, `mpmath`, `click` unless they
    get a user. `PyYAML` stays if P-04 is approved.
  - Add a minimal `pyproject.toml` with `[tool.pytest.ini_options] pythonpath = ["."]`, and
    remove the `sys.path` hacks from the tests.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. `requirements.txt` (runtime, UTF-8, incl. PyYAML for P-04), `requirements-dev.txt`, and `pyproject.toml`.

### P-09 GUI tidy-up
- **Status:** `done`
- **What:** Rename `self.layout` → `self.main_layout`. Move `show()` to `main.py`. Replace the
  `from ..logger import *` imports with explicit ones. Remove the import-order trap in
  `src/__init__.py`. Write `log.log` to a `logs/` folder.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. Log file is now `logs/log.log` (git-ignored).

### P-10 Fill test gaps for `src`
- **Status:** `done`
- **What:** Tests for the FK↔IK round trip over a grid of reachable points, for tip closure,
  for robot state after a failed `set_end_point`, and for `get_limits` (non-empty, inside the
  reach circles). Replace the commented-out mock tests.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. Found bug B-08 (FK branch), which is covered by a strict xfail test, see P-15.

### P-11 Canvas usability
- **Status:** `done`
- **What:** Choose the mouse behaviour (A: drag while the left button is held, like the legacy app;
  B: keep the click-to-toggle follow mode). Enable zoom and pan (pyqtgraph supports both natively;
  currently `setMouseEnabled(False)`). Lock the aspect ratio 1:1 so circles look round. Show the
  live pen position and motor angles in a status bar.
- **Decision needed:** mouse mode A or B?
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17 as part of the GUI rework (mouse mode A: press and drag, your choice). Zoom/pan/fit, 1:1 aspect, status bar with pen, angles, cursor, zoom. See 08_gui_architecture.md.

### P-12 Correct workspace boundary
- **Status:** `done`
- **What:** Compute the real singular boundary for any l2 ≠ l4 (the point on segment A→P at
  distance l2 from A, instead of the midpoint). Alternatively, compute the reachable area by
  sampling the plane and shade it.
- **Effort:** S–M
- **Your notes:**
- **Result:** Done 2026-12-17. Exact point on A→C at distance l2. Returned as polylines (no lines bridge the gaps), 720 samples.

### P-15 Make FK and IK agree on the assembly mode (B-08)
- **Status:** `done`
- **Found by:** P-10 tests
- **What:** IK always builds the elbows-out pose. FK (`set_motor_angles`) instead picks the
  circle intersection with the higher y. For ~25 % of reachable points (all at y ≤ 65 mm with
  default lengths) these are different poses, so FK(IK(M)) ≠ M. Proposed fix: FK computes
  both intersections and returns the one whose IK reproduces the given motor angles (the
  elbows-out one). If neither does, it raises `ValueError` ("pose not reachable in this
  assembly mode"). Remove the xfail marker from `test_forward_inverse_roundtrip_everywhere`.
- **Why it matters:** the knobs (P-06) use FK. Without the fix, turning a knob near the
  motors would make the drawing jump to a different pose.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. Both intersections can be valid elbows-out poses, so FK keeps the one nearest the current pen; the triangle check got a 1e-9 relative tolerance. Round trip passes everywhere; xfail removed.

### P-16 Drag smoothing
- **Status:** `done`
- **Requested by:** you (2026-12-17)
- **What:** Optional smoothing of the mouse drag, so the pen glides after the cursor instead of
  copying every jitter.
- **Result:** Done 2026-12-17. `PenSmoother` (exponential, frame-rate independent, τ up to 0.25 s),
  slider in the Motion card (default 30 %, remembered), lag "string" on the canvas. See
  [08 §9](08_gui_architecture.md#9-drag-smoothing-exponential-approach-smoothingpy).

### P-17 Record and replay pen motion
- **Status:** `done`
- **Requested by:** you (2026-12-17)
- **What:** Record the pen motion (with ink) and replay it as an animation.
- **Result:** Done 2026-12-17. `MotionRecorder`: R / P shortcuts, speed 0.5–4×, loop, manual input
  stops the replay, save/open as `*.motion.json`, ghost path on the canvas, REC/▶ badge. Replay
  drives the robot through the same ViewModel and CAN path as a live drag. See
  [08 §10](08_gui_architecture.md#10-record--replay-one-more-input-source-recordingpy).

### P-13 Firmware: receive `Set_motors` (outside this app)
- **Status:** `done`
- **What:** In `03_SW/2_Firmware`: add a CAN filter, call `HAL_CAN_Start`, and add an RX
  interrupt that decodes `Set_motors` and feeds the targets into the TCurve stepping. Listed
  here because without it P-05/P-06 can't be tested on hardware.
- **Effort:** M
- **Progress (2026-12-17, on request):** CAN layer done: `Core/Inc|Src/can_protocol.*` (CSV
  messages, Intel byte order) and `can_comm.*` (filter IDs 10/15/50, `HAL_CAN_Start`, RX
  interrupt, `Req_mcu` replies); since P-19 the handling lives in `robot_comm`, shared with UART
  and RTT. **Still open:** feeding `Set_motors` targets into the stepping
  (`robot_comm::takeSetMotors` is ready, nothing calls it yet; the `A4988` class can do the steps).
- **Result:** Done 2026-12-17. `applyCommands()` in `main.cpp` feeds `robot_comm` targets into
  `A4988::moveTo()` (absolute steps, constant 2000 steps/s, `STEP_INTERVAL_TICKS`). The first
  `Set_motors` after a reset only sets the counters (no homing: the arms must be in the pose the
  app shows at Connect). Positions go back in `Config_cur_step`. No acceleration ramp yet (TCurve).

### P-19 UART and RTT links that bypass CAN
- **Status:** `done`
- **Requested by:** you (2026-12-17): talk to the STM32 directly over UART, with an option in the
  app; you chose **both** UART (USART2 + USB adapter) and RTT (over the ST-Link's SWD pins).
- **What:** One stream frame around the unchanged CSV payloads, used by both links. App: link
  picker, `SerialMotorLink`, `RttMotorLink`, `MotorUnits`. Firmware: `robot_comm` shared by all
  links, `StreamComm` + `Uart2` + `Rtt`, `rtt_server.cfg`.
- **Result:** Done 2026-12-17. See [04](04_communication.md#uart-and-rtt-links-bypassing-can).
  201 tests, 100 % coverage; firmware frame bytes pinned in `test_stream_protocol.py`. Not yet
  tried on hardware.

### P-20 Smooth motion: look-ahead queue, constant acceleration, shared settings
- **Status:** `done`
- **Requested by:** you (2026-12-17): variable timer period, constant acceleration and max velocity
  as in TCurve, a buffer of the incoming points that looks ahead (keep the speed towards far points,
  slow down in time for close ones). Your choices: limits **per motor** (option b), flow control by
  the firmware **reporting free queue slots**, slider moves **queued** like any point (option a),
  fix the gear ratio, and **all settings in one place, `03_SW/0_Settings`**.
- **What:** Firmware: `motion_planner` (queue, corner and braking speeds), `step_generator`
  (per-step accelerate/cruise/brake, Bresenham follower), TIM2 interrupt with variable period,
  `Set_motors` kept in order, `Status_queue` (ID 104) + `Req_mcu` bit 4, firmware 0.2. App:
  `StreamMotorLink` holds points until the robot has room, 20 ms pump in the view model, queue in
  the Connection card. Settings: `0_Settings/settings.yaml` (moved from `1_ControlApp/config.yaml`,
  plus `motion` and `motor.invert`), `generate.py` → `settings.h`.
- **Result:** Done 2026-12-17. See [04](04_communication.md#firmware-motion). Gear ratio 3.75 →
  12000 steps per arm turn on both sides (the firmware still assumed 3). 39 firmware PC tests,
  239 app tests at 100 % coverage; ARM build 18.5 KB / 32 KB flash, 4.9 KB RAM.
- **Tried on the board (2026-12-17, motors unplugged):** all cases of `test/hardware_test.py` pass
  (see [04](04_communication.md#firmware-motion)). Found and fixed on the way: the app's sent-count
  after a reconnect, RTT polling too slow for short points, the float maths in the step interrupt
  (56 → 8.4 µs). Now 60 firmware PC tests, 240 app tests. Still to try with motors connected.

### P-21 Max speed and acceleration from the GUI, changed at runtime
- **Status:** `done`
- **Requested by:** you (2026-12-17): change max speed and acceleration from the GUI, and let the
  firmware change them while it runs.
- **What:** Protocol: `Set_motion` (ID 20: max velocity 16 bits, acceleration 24 bits),
  `Config_motion` (ID 105, plus Pending), `Req_mcu` bit 5, firmware 0.3. Firmware:
  `Planner::requestLimits` applies higher limits and a lower max velocity at once (the step
  generator brakes down to it); a lower acceleration waits until the queue is empty, while
  `Status_queue` reports no free slots. App: *Robot speed* card (steps/s, steps/s², hint in °/s at
  the arm), `RobotViewModel.set_motion_limits`, sent at once and on every Connect;
  `settings.yaml → motion` gives the start values. `max_speed_jump` stays a setting.
- **Result:** Done 2026-12-17. See [04](04_communication.md#firmware-motion). 70 firmware PC tests,
  256 app tests at 100 % coverage. On the board (motors unplugged) `hardware_test.py` cases G–G3
  pass: higher limits at once, max velocity lowered mid-move without a stop or lost steps, a lower
  acceleration pending until the stop and then exact to 0.05 %.

---

## Answered questions

- **Q1 – Steps per revolution and microstepping?** (e.g. 200 steps × 16 µsteps, any gearbox/belt ratio?)
  - Answer: yes, there is gear ratio, put it into config, i need to find out what it is, put 3 as default
- **Q2 – `Set_motors` meaning:** an absolute target step (signed int32?) or a relative delta?
  Little-endian?
  - Answer: absolute as default, add flag relative=false as default
- **Q3 – Zero reference:** what motor angle φ1/φ3 corresponds to step 0? Is there a homing
  procedure or end stops?
  - Answer: Everything is calculated from X axis, there  is no homing procedure yet.
- **Q5 – `Value Range` column in `MotorCAN.csv`:** is it the *number of values* (2^n, as in most
  rows: 8, 16384, 4096, 2) or the *maximum value* (as in `Config_firmware` = 255, and
  `Set_motors` = 2³²−1 after P-07)? I'll make all rows consistent once you decide. The C struct field
  is called `max_value`, which suggests the maximum.
  - Answer: maximum value, I send it as integer and 4294967295 is the maximum decimal value that 32 bit uint can represent
  - Result: done 2026-12-17. All rows converted. Microstepping is encoded as log2 of the divisor (your choice), max 4, initial 4.
