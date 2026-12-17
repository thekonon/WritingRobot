# 06 – Current state (2026-12-17, branch `ControlAppRework`)

## Summary

The app is a **working kinematics visualiser** with a single codebase (`src/`). You can move
the pen tip with the mouse and see the five-bar linkage follow. Unreachable targets are handled
safely. Settings come from `config.yaml`. A tested interim CAN handler exists, but the robot
is **not controlled yet**: the GUI doesn't send CAN, the control widgets are not connected,
and the firmware cannot receive CAN.

| Area | Maturity |
|------|----------|
| Inverse kinematics | ✅ exact, state-safe, tested on a dense grid |
| Forward kinematics | 🟡 correct in the working area; wrong branch near and below the motors (B-08) |
| Visualisation | ✅ works, with the correct workspace boundary; fixed view, no zoom (P-11) |
| Mouse interaction | ✅ toggle follow mode; out-of-reach shows a red ✖ and keeps the pose |
| Control panel (buttons/knobs) | 🔴 UI only, no behaviour (P-06) |
| CAN communication | 🟡 interim handler in `src/communication`, tested on a virtual bus, not CSV-based, not wired (P-05) |
| Protocol definition | 🟡 CSV validated; byte order, signedness and "Value Range" meaning undefined (Q5) |
| Config | ✅ one source: `config.yaml` → `src/config.py` |
| Packaging / tooling | ✅ UTF-8 runtime/dev requirements, pytest config, no path hacks |

## Bugs

| ID | Where | Bug | Status |
|----|-------|-----|--------|
| B-01 | `Robot.set_end_point` | Stored the point before IK, so a failure left an inconsistent state | ✅ fixed (P-02) |
| B-02 | `Robot._recalculate` | Snapped angles below 0.05 rad to 0, causing up to 7.9 mm error | ✅ fixed (P-03) |
| B-03 | same | `% 6.28` instead of 2π | ✅ fixed (P-03) |
| B-04 | `DrawingWidget.on_mouse_dragged` | Uncaught `ValueError` out of reach | ✅ fixed (P-02) |
| B-05 | legacy `MotorDataFrame.set_data` | Motor bytes overwrote each other | ✅ fixed while porting (P-01) |
| B-06 | legacy `MainWindow.update_gui` | Motor 2 shown at double the angle | ✅ gone with the legacy GUI (P-01) |
| B-07 | `create_c_file.py` | Ran on import, paths depended on the working directory | ✅ fixed (P-07) |
| B-08 | `Robot._calculate_end_point` / `find_circle_intersections` | FK always takes the **higher-y** intersection, but the elbows-out IK pose isn't always that one. FK(IK(M)) ≠ M for ~25 % of reachable points, all at y ≤ 65 mm (default lengths). | 🔴 open (P-15) |

## Technical debt / smells

- `get_limits` and `_solve` duplicate some geometry with `mixins.find_circle_intersections`
  and `Circle.intersection`. The two intersection helpers could be merged.
- `ControlPanelKnobs` uses plain `QDial` (0–100). `MotorDial` (ported) is not used yet.
- The interim CAN handler calls `sudo ip link …` through `os.system` (P-05 removes this).
- The units are still split: mm in the GUI, radians in `Robot`, degrees in the interim CAN encoding,
  and steps in the CSV. P-05 introduces the single conversion point.
- Style: `mixins.py`, `circle.py` and the `__init__.py` files have minor flake8 findings
  (long lines, unused import, missing final newline).
