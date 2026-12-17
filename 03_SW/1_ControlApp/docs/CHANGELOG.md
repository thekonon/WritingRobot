# Changelog

Implemented changes, newest first. Each entry references its proposal from
[07_proposals.md](07_proposals.md) (done ones are archived in [09_done_proposals.md](09_done_proposals.md)).

## 2026-12-17 – Robot speed from the GUI (P-21)

- **GUI:** new *Robot speed* card: max speed (steps/s, up to 16 000) and acceleration (steps/s²)
  of each motor, with the arm's °/s and the time to full speed. Sent on Enter and on every Connect;
  the start values come from `settings.yaml → motion`. The robot line shows the limits in use and
  *new ones when stopped* while they wait.
- **Protocol:** `Set_motion` (ID 20) and `Config_motion` (ID 105), `Req_mcu` bit 5; `MotorCAN.csv`
  and `data.c` now 29 signals. Firmware 0.3. The interim CAN link ignores the limits (P-05).
- **Firmware:** higher limits and a lower max velocity apply at once, also while moving (the
  motors brake down smoothly); a lower acceleration waits until the queue has run out.
- **Tested:** 70 firmware PC tests, 256 app tests (100 %); on the board the new hardware cases
  G–G3 pass.

## 2026-12-17 – P-20 tried on the board

- **Hardware test** (`2_Firmware/test/hardware_test.py`, motors unplugged): one 6000-step move takes
  2.1440 s on the chip (formula + rounding: 2.1437 s); the same move as 100 points, 3 × the queue,
  takes the same time in one movement; reversal, across 0 (−5, +5), a 400-point circle and 300
  one-step points all pass, no late timer periods.
- **Fixed (app):** after a reconnect the app counted its `Set_motors` from 0 while the robot counts
  since its reset, so it believed 65534 were in flight and sent nothing. It now takes over the
  robot's count from the first `Status_queue`. Keep-alive also asks for the queue, so the card's
  "moving" stays current. New regression test.
- **Faster step interrupt:** integer maths instead of software float (`step_generator.cpp`):
  `next()` 56 → 8.4 µs, interrupt 62 → 12.9 µs. `max_velocity` is capped at 16 000 steps/s.
- **Robustness:** if planning ever takes longer than the next delay, the timer restarts at once
  (counted in `stepDiag.late`) instead of waiting 65 ms. New `stepDiag` diagnostics in `main.cpp`.
- **RTT:** OpenOCD polls every 5 ms (`rtt_server.cfg`), so short points don't drain the queue.
- **Tests:** firmware 60 (new `protocol_tests`: CAN payloads, stream frames, a whole link pinned to
  the app's bytes; planner: integer limits, 3-million-step move, inverted motor). App 240, 100 %.

## 2026-12-17 – Smooth motion and shared settings (P-20)

- **Firmware:** `Set_motors` now go into a look-ahead queue (`motion_planner.h/.cpp`, 32 moves) and
  run with constant acceleration (`step_generator.h/.cpp`): TIM2 at 1 MHz with a variable period per
  step, max velocity 3000 steps/s, acceleration 20000 steps/s², corner speed jump 200 steps/s, per
  motor. Both motors start and arrive together. Towards far points the speed is kept, before close or
  last points the motors brake in time. Replaces the constant 2000 steps/s `moveTo()` stepping.
- **Protocol:** `Status_queue` (ID 104: free slots, queue size, received count, moving) answers every
  `Set_motors`; `Req_mcu` bit 4 asks for it. `MotorCAN.csv` and `data.c` updated (23 signals).
  Firmware version 0.2.
- **App:** UART/RTT links keep the points of the path in order and send them as the robot has room
  (`free − (sent − received)`); a 20 ms pump while points wait; the Connection card shows the queue.
- **Settings:** new `03_SW/0_Settings/settings.yaml` holds all settings (moved from
  `1_ControlApp/config.yaml`, which is gone; new sections `motion` and `motor.invert`).
  `0_Settings/generate.py` writes the firmware's `settings.h`; a test fails while it is stale.
  `main.py --config` picks another file. Firmware build paths (VS Code extension, CubeIDE) include it.
- **Fixed:** the gear ratio is 3.75 on both sides now (12000 steps per arm turn); the firmware still
  used 3 (9600), so its shortest-way logic would have picked wrong targets.
- **Tests:** firmware `planner_tests` (17) and `comm_tests` (6) next to `motion_tests` (16): all
  pass. App: 239 tests, 100 % coverage. ARM build 18.5 KB / 32 KB flash, 4.9 KB RAM.
- **Removed:** the unused TCurve demo in `main.cpp` (`t_max`, `new_period`) and
  `update_timer_period_us()`.

## 2026-12-17 – Shortest way across 0 (firmware)

- **Firmware:** `motion::nearestTarget()` (`motion_wrap.h/.cpp`): a wrapped target (0 … 9599) becomes
  the absolute target nearest to the motor's current target, so arms cross 0 and go below it the short
  way (at 5, request 9595 → −5). `applyCommands()` uses it; `Config_cur_step` reports the angle
  within one turn instead of clamping negatives to 0. `STEPS_PER_ARM_TURN` = 9600 in `main.cpp`.
- **Tests:** new `03_SW/2_Firmware/test` (CMake + Unity from 3_TCurveLib, fake HAL): 16 tests, incl.
  the real `A4988` class stepping 5 → −5 in 10 pulses and a sweep across 0 both ways. All pass.
  ARM build 16.9 KB / 32 KB flash.

## 2026-12-17 – Link diagnostics

- **Found:** "nothing happens on Connect" was RTT without a running OpenOCD server; the board itself
  runs the new firmware (RTT block found at 0x20000568).
- **App:** the UART/RTT links now read the robot's replies (`poll()` → `RobotInfo`); the Connection
  card shows whether and what the robot answers. Keep-alive asks for `Config_cur_step`. The RTT link
  starts/stops OpenOCD itself (`rtt.start_server`, `rtt.openocd`, `rtt.firmware_dir`), output in
  `logs/openocd.log`. Connection events are logged at INFO; tests log to a temp folder.
- **Verified on the board:** Connect over RTT started OpenOCD in 1.2 s; the robot answered firmware
  0.1, 1/16 microstepping, steps 0/0, and every keep-alive. 216 tests, 100 % coverage.

## 2026-12-17 – Link status LED

- **Firmware:** `updateStatusLed()` in `main.cpp`: slow blink = no PC, double flash = UART,
  triple flash = RTT (valid frame within 1.5 s). Replaces the plain heartbeat.
- **App:** `MotorLink.keep_alive()`, sent every `KEEP_ALIVE_MS` (500) while connected; UART/RTT send
  an empty `Req_mcu`, CAN does nothing. A failing keep-alive shows "Connection lost".
- **Tests:** 204 passed, 100 % coverage; firmware parser accepts the keep-alive without replying.

## 2026-12-17 – Firmware drives the motors (P-13)

- **Firmware:** `A4988::moveTo()` (absolute target, per-step direction with DIR setup tick) and
  `setStepInterval()` (speed limit). `applyCommands()` in `main.cpp`: `Set_motors` → both motors,
  first target after reset syncs the counters, `Set_stepps` → motor 1, positions → `Config_cur_step`.
  Removed the 1 s test step; the LED now blinks at 1 Hz as a heartbeat. Settings at the top of
  `main.cpp`: `STEP_INTERVAL_TICKS` (5 = 2000 steps/s), `MOTOR_*_INVERT`.
- **Verified:** host test of the tracking (turn-around, retarget mid-move, speed limit, DIR never
  changes on a STEP edge); ARM build 15.7 KB / 32 KB flash. Not yet on hardware.

## 2026-12-17 – UART and RTT links (P-19)

- **App:** link picker in the Connection card (CAN / UART / RTT (ST-Link)), start value
  `connection.link`. New `SerialMotorLink` (pyserial, `serial` section) and `RttMotorLink`
  (TCP to OpenOCD, `rtt` section) send the CSV `Set_motors` in absolute steps via the new
  `stream_protocol.py` frames and `MotorUnits`. `RobotViewModel.select_link()` + `linkChanged`.
  `pyserial==3.5` added to `requirements.txt`.
- **Firmware:** message handling moved from `can_comm` into the shared `robot_comm`; new
  `stream_frame`, `StreamComm`, `Uart2` (USART2 PA2/PA3, register level, IRQ-driven) and `Rtt`
  (SEGGER-compatible control block) + `rtt_server.cfg`. Main loop no longer blocks in `HAL_Delay`
  (the links are polled); the 1 s LED/test-step cadence is unchanged. 15.2 KB flash, 3.4 KB RAM.
- **Tests:** 201 passed, 100 % coverage. `test_stream_protocol.py` pins the frames to bytes
  produced by the firmware code; firmware stream path host-tested (resync, replies, back-pressure).
- **Not yet:** tried on hardware; app-side reading of `Config_*` replies (P-05).

## 2026-12-17 – Firmware CAN layer (part of P-13)

- **Firmware (`03_SW/2_Firmware`):** new `can_protocol.h/.cpp` (encode/decode of all
  `MotorCAN.csv` messages, Intel byte order, no HAL so it can be tested on a PC) and
  `can_comm.h/.cpp` (16-bit list filter for IDs 10/15/50, `HAL_CAN_Start`, FIFO0 RX interrupt,
  `Req_mcu` → `Config_*` replies). Hooked into `main.cpp` (`init` + `process`) inside USER CODE blocks.
- **Verified:** full ARM build (12.9 KB / 32 KB flash); byte layout of all 7 messages matches an
  independent Python reference. Not yet tested on hardware.
- **Open:** `Set_motors` → TCurve stepping; the app side (P-05) must use the same byte order.

## 2026-12-17 – 100 % test coverage

- **Tests:** 61 new tests (117 → 178) covering every line of `src/`. New files `test_mixins.py`,
  `test_motor_link.py`, `test_workspace.py`; many GUI input paths (wheel, double-click, Space-pan,
  hover, dials, file dialogs) and error branches. See [05_testing.md](05_testing.md#coverage).
- **Tooling:** `pytest-cov` in `requirements-dev.txt`, coverage settings in `pyproject.toml`,
  `.coverage` / `htmlcov/` git-ignored.
- **Code:** `create_c_file.py` got a testable `main(output)`; the unreachable branch in
  `value_to_hex` is marked `# pragma: no cover`. No behaviour changed.
- **Found:** B-10 (misleading message for a misspelled CAN interface) → proposed fix in P-18.

## 2026-12-17 – Proposals split, drag smoothing, record & replay

- **Docs:** implemented proposals and answered questions moved to
  [09_done_proposals.md](09_done_proposals.md); 07 now holds only open items (P-05, P-13, P-14, Q4).
- **P-16 Drag smoothing:** `src/gui/smoothing.py` (`PenSmoother`), slider in the new *Motion* card,
  lag "string" on the canvas. Default 30 %, stored in QSettings.
- **P-17 Record & replay:** `src/gui/recording.py` (`MotionRecorder`). Record (R), play (P),
  speed 0.5–4×, loop, save/open `*.motion.json` (Ctrl+S / Ctrl+O), ghost path layer, REC/▶ badge.
  Manual input during replay stops it.
- **Fix found by the new tests:** timers use `time.perf_counter`; `time.monotonic` has only ~16 ms
  resolution on Windows and stalled the smoother.
- **Tests:** `test/test_motion.py` (fake clock) + 2 GUI tests. 117 passed.

## 2026-12-17 – GUI rework, B-08, Q5

- **GUI rewritten from scratch** (`src/gui/`). Its architecture is explained in
  [08_gui_architecture.md](08_gui_architecture.md).
  - **Structure:** MVVM with a single `RobotViewModel` and a `MotorLink` interface. `app.py` is the
    composition root.
  - **Canvas:** a custom `QPainter` canvas replaces pyqtgraph, and pyqtgraph and numpy are removed
    from `requirements.txt`. It caches its static layer, supports HiDPI, zoom around the cursor,
    pan, and animated fit, and shades the exact reachable area.
  - **Interaction:**
    - press-and-drag with a grab offset; out-of-reach targets slide along the edge (bisection)
      and show a red ✖
    - arrow-key nudging
    - an ink trail (I / Ctrl+E)
  - **Sidebar:** painted motor dials and exact X/Y and angle inputs with red-flash rejection.
    Connect/Disconnect has a status dot and an error text, and sends at most 50 Hz (newest wins).
  - **Look:** dark and light design tokens (Ctrl+T). The theme and window geometry are remembered
    (QSettings). `config.yaml → app.theme` sets the first-start default.
  - **Proposals closed:** P-11 (mouse mode A) and P-06 (using the interim CAN format).
  - Removed `control_panel.py`, `drawing_widget.py`, `gui.py` and `motor_dial.py`.
    `AngleDial` replaces `MotorDial`.
- **P-15 / B-08** FK now matches IK everywhere. If both intersections are valid, the one nearest the
  current pen wins. `law_of_cosine_angle` tolerates rounding at folded poses.
- **Q5** `MotorCAN.csv` `Value Range` = maximum value in all rows. Microstepping is encoded as log2
  (max 4, initial 4). The generator validates `max ≤ 2^n − 1`. `data.c` regenerated.
- **B-09** (found by a new test) The ink trail lost its pen-down point.
- Tests: 63 → **97**. New: ViewModel, view transform and headless GUI tests (`conftest.py`).

## 2026-12-17 – Phase 1 + 2 (approved proposals)

- **P-04** `config.yaml` + `src/config.py` (frozen dataclasses, defaults, strict validation).
  Includes the Q1–Q3 answers: `motor.gear_ratio: 3` (placeholder), `can.relative: false`.
  Removed `src/constants.py`.
- **P-02** `Robot.set_end_point` / `set_motor_angles` are atomic (`_solve()` is pure).
  The canvas keeps the last valid pose and shows a red ✖ at an unreachable mouse position. Fixes B-01, B-04.
- **P-03** Removed the 0.05 rad angle snap, normalised with `math.tau`. Fixes B-02 (up to 7.9 mm error), B-03.
- **P-12** `Robot.get_limits()` returns the exact singular boundary for any l2/l4, as polylines.
- **P-09** `self.layout` → `self.main_layout`, `show()` moved to `main.py` (now has `main()`),
  explicit imports, no import-order trap, logs go to `logs/log.log`.
- **P-01** Deleted the legacy `gui/` package. Ported to `src/communication/` (CAN handler with
  B-05 fixed, settings from `CanConfig`; encoders) and `src/gui/motor_dial.py`. Moved
  `Main_scheme.dft` to `docs/mechanics/`. Dropped `test_calculations.py` and the scratch files.
- **P-07** `create_c_file.py`: `__main__` guard, paths relative to the script, row validation
  with line numbers, C struct widened (`uint16_t id`, `uint32_t` values, `char source[11]`).
  CSV: `Set_stepps` 65 → 14 bits, `Set_motors` range 2³² → 2³²−1. Regenerated `data.c`. Fixes B-07.
- **P-08** UTF-8 `requirements.txt` (runtime only), `requirements-dev.txt`, and `pyproject.toml`
  with the pytest config. Removed the `sys.path` hacks from the tests.
- **P-10** New tests: config, CAN handler (virtual bus), datamatrix, and robot state safety,
  tip closure, FK↔IK round trip, and workspace curve. **63 passed, 2 xfailed.**
- New findings: **B-08** (FK picks the wrong branch near the motors) → **P-15**, and
  **Q5** (meaning of the CSV `Value Range` column).

## 2026-12-17 – Docs

- Docs created (`docs/`), describing the state of branch `ControlAppRework`. No code changes.
