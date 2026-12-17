# 06 – Current state (2026-12-17, branch `ControlAppRework`)

## Summary

The app is a **polished control GUI** for the five-bar robot:
- **Canvas:** a zoomable canvas with the exact reachable area, drag-to-move with sliding at the edges, and an ink trail.
- **Controls:** motor dials, exact X/Y and angle inputs, and dark and light themes.
- **Connection:** a working Connect button that streams motor angles at ≤ 50 Hz over CAN, UART or RTT (ST-Link).
- **Motion:** drag smoothing, and recording / replaying / saving pen motion (replay drives the robot like a live drag).
- **Structure:** MVVM, covered by headless GUI tests.

Over **UART and RTT** the app already sends `Set_motors` steps that the firmware decodes (P-19).
Over CAN it still sends the interim format (ID 0, degrees, P-05). The firmware drives both motors
to the received targets (P-13) at a constant speed; there is no homing or acceleration ramp yet.

| Area | Maturity |
|------|----------|
| Inverse kinematics | ✅ exact, state-safe, tested on a dense grid |
| Forward kinematics | ✅ consistent with IK everywhere (B-08 fixed), continuity-based branch choice |
| Visualisation | ✅ custom QPainter canvas, cached static layer, HiDPI, zoom/pan/fit, legend |
| Interaction | ✅ drag, edge sliding, keyboard nudge, dials, typed values, red-flash feedback |
| Motion | ✅ exponential drag smoothing, record/replay with speed and loop, JSON takes |
| Theming | ✅ dark/light design tokens, remembered between sessions |
| CAN communication | 🟡 Connect/Disconnect and throttled sending work (virtual bus tested), but the format is interim (P-05) |
| UART / RTT links | 🟡 CSV `Set_motors` in steps, link picker, flow control on `Status_queue` (P-20), speed limits from the GUI (P-21); RTT tested on the board, UART not yet |
| Protocol definition | 🟡 CSV validated with max-value semantics (Q5); Intel byte order assumed on both sides, not yet in the CSV |
| Firmware side | 🟡 CAN, UART and RTT receive the CSV protocol; `Set_motors` are queued and run with look-ahead and constant acceleration (P-20), limits changeable at runtime (P-21): 70 PC tests, and a hardware test on the board (timing to 0.02 %, motors unplugged); no homing; not yet tried with motors |
| Config | ✅ `03_SW/0_Settings/settings.yaml` → `src/config.py` and (generated) firmware `settings.h`; UI preferences in QSettings |
| Packaging / tooling | ✅ UTF-8 runtime/dev requirements, pytest config; 4 runtime deps (pyserial added for UART) |

## Bugs

| ID | Where | Bug | Status |
|----|-------|-----|--------|
| B-01 … B-07 | | see [CHANGELOG](CHANGELOG.md) | ✅ fixed |
| B-08 | FK | FK took the higher-y intersection, so FK(IK(M)) ≠ M for ~25 % of points | ✅ fixed (P-15). It turned out to have two causes: (1) both intersections can be valid elbows-out poses, so the one nearest the current pen wins; (2) the triangle check rejected points 1e-14 mm off a folded arm, so it now has a 1e-9 relative tolerance and the `acos` argument is clamped. |
| B-09 | ink trail | The pen-down point was lost because `inkChanged` was emitted after the first trail point | ✅ fixed (found by `test_canvas_renders`) |
| B-10 | `CanMotorLink.open` | A misspelled `can.interface` (e.g. `vritual`) shows "SocketCAN only exists on Linux": python-can's `CanInterfaceNotImplementedError` is a `NotImplementedError`, which the link reads as "socketcan on Windows" | 🔴 open, see P-18 (found while adding coverage tests) |

## Technical debt / smells

- `get_limits` and `_solve` duplicate some geometry with `mixins.find_circle_intersections`
  and `Circle.intersection`. The two intersection helpers could be merged (`find_circle_intersections`
  is now unused by `Robot`).
- `RobotViewModel.is_reachable` and `_furthest_reachable` call `Robot._solve` (a private method).
  A public `Robot.can_reach(point)` would be cleaner.
- The interim CAN handler calls `sudo ip link …` through `os.system` (P-05 removes this).
- `mypy` can't check `src/gui` with PySide6 6.7.0: its bundled `QtGui.pyi` has a syntax error.
  Upgrading PySide6 should fix it.
- `mixins.check_if_point_is_in_both_circles` and `find_circle_intersections` are unused by the app;
  they are covered by `test_mixins.py` only so they don't rot (P-18 proposes deleting them).
- `Calculations.value_to_hex` has an unreachable check (`after_decimal > 2**8`); the whole class goes with P-05.
- Style: `mixins.py`, `circle.py` and some `__init__.py` files have minor flake8 findings.
  `src/gui` is black-formatted and flake8-clean (line length 110).
