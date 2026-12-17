# 07 – Proposals

Set each **Status** to `approved`, `rejected`, `on-hold`, or leave it as `proposed`.
Add constraints under **Your notes**. Then tell me which ones to implement.
Bug IDs (B-xx) refer to [06_current_state.md](06_current_state.md).

Suggested order: **Phase 1** (correctness and hygiene, small and safe) → **Phase 2**
(consolidation) → **Phase 3** (actually drive the robot, which needs the answers to the
open questions at the bottom).

---

## Phase 1 – Correctness & hygiene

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

### P-10 Fill test gaps for `src`
- **Status:** `done`
- **What:** Tests for the FK↔IK round trip over a grid of reachable points, for tip closure,
  for robot state after a failed `set_end_point`, and for `get_limits` (non-empty, inside the
  reach circles). Replace the commented-out mock tests.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. Found bug B-08 (FK branch), which is covered by a strict xfail test, see P-15.

---

## Phase 2 – Consolidate into one app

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

### P-09 GUI tidy-up
- **Status:** `done`
- **What:** Rename `self.layout` → `self.main_layout`. Move `show()` to `main.py`. Replace the
  `from ..logger import *` imports with explicit ones. Remove the import-order trap in
  `src/__init__.py`. Write `log.log` to a `logs/` folder.
- **Effort:** S
- **Your notes:**
- **Result:** Done 2026-12-17. Log file is now `logs/log.log` (git-ignored).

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

---

## Phase 3 – Drive the robot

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

### P-13 Firmware: receive `Set_motors` (outside this app)
- **Status:** `proposed`
- **What:** In `03_SW/2_Firmware`: add a CAN filter, call `HAL_CAN_Start`, and add an RX
  interrupt that decodes `Set_motors` and feeds the targets into the TCurve stepping. Listed
  here because without it P-05/P-06 can't be tested on hardware.
- **Effort:** M
- **Your notes:**

### P-14 Fix CAN IDs in `01_Doc/TECHNICAL_DOCS.md`
- **Status:** `proposed`
- **What:** Replace the wrong hex IDs with the values in [04](04_communication.md#message-matrix-motorcancsv),
  and point that document to these docs for the ControlApp section.
- **Effort:** XS
- **Your notes:**

---

## Open questions

Answer inline:

- **Q1 – Steps per revolution and microstepping?** (e.g. 200 steps × 16 µsteps, any gearbox/belt ratio?)
  - Answer: yes, there is gear ratio, put it into config, i need to find out what it is, put 3 as default
- **Q2 – `Set_motors` meaning:** an absolute target step (signed int32?) or a relative delta?
  Little-endian?
  - Answer: absolute as default, add flag relative=false as default
- **Q3 – Zero reference:** what motor angle φ1/φ3 corresponds to step 0? Is there a homing
  procedure or end stops?
  - Answer: Everything is calculated from X axis, there  is no homing procedure yet. 
- **Q4 – Streaming model:** should the app stream individual points (the MCU's TCurve smooths
  each move), or send whole paths/trajectories later (e.g. for drawing SVGs)?
  - Answer: Thats still open point, but i think i need to send less points due to CAN limitation and do the smooting via TCurve lib in the MCU
- **Q5 – `Value Range` column in `MotorCAN.csv`:** is it the *number of values* (2^n, as in most
  rows: 8, 16384, 4096, 2) or the *maximum value* (as in `Config_firmware` = 255, and
  `Set_motors` = 2³²−1 after P-07)? I'll make all rows consistent once you decide. The C struct field
  is called `max_value`, which suggests the maximum.
  - Answer: maximum value, I send it as integer and 4294967295 is the maximum decimal value that 32 bit uint can represent
  - Result: done 2026-12-17. All rows converted. Microstepping is encoded as log2 of the divisor (your choice), max 4, initial 4.
