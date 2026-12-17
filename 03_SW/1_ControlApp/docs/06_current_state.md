# 06 – Current state (2026-12-17, branch `ControlAppRework`)

## Summary

The app is a **working kinematics visualiser**. You can move the pen tip with the mouse
and see the five-bar linkage follow. It **does not control the robot yet**: there is
no CAN in the current app, the control widgets are not connected, and the firmware cannot
receive CAN. The legacy app in `gui/` still holds the only CAN code and should be merged into `src/`.

| Area | Maturity |
|------|----------|
| Inverse kinematics | ✅ works, tested (with one accuracy bug) |
| Forward kinematics | 🟡 implemented, untested, not used by the GUI |
| Visualisation | ✅ works; fixed view, no zoom |
| Mouse interaction | 🟡 toggle follow mode; crashes the slot when out of reach |
| Control panel (buttons/knobs) | 🔴 UI only, no behaviour |
| CAN communication | 🔴 missing in `src`, buggy in legacy `gui` |
| Protocol definition | 🟡 CSV exists, small errors, byte order and step scaling undefined |
| Config | 🟡 constants in 3 places (`src/constants.py`, `gui/constants.py`, unused `settings.yaml`) |
| Packaging / tooling | 🟡 UTF-16 `requirements.txt`, Windows-only dep, `sys.path` hacks in tests |

## Verified bugs

Each of these was reproduced on 2026-12-17.

| ID | Where | Bug | Effect |
|----|-------|-----|--------|
| B-01 | `src/mechanics/robot.py` `set_end_point` | Stores `_r_m` **before** `_recalculate()`. If IK raises, the robot keeps the unreachable point and the old angles. | `get_end_point()` returns `(500, 500)` while the drawing shows the old pose. The exception goes up to the Qt slot. |
| B-02 | `src/mechanics/robot.py` `_recalculate` | Snaps angles with \|φ\| < 0.05 rad to 0. | Left and right arm tips drawn up to **7.9 mm** apart, and spurious "error is …" warnings. |
| B-03 | same | `% 6.28` instead of `% (2π)`. | Angles near 2π are off by about 0.003 rad. Small, but wrong. |
| B-04 | `src/gui/drawing_widget.py` `on_mouse_dragged` | `ValueError` from `set_end_point` is not caught. | Traceback on every mouse move outside the workspace. |
| B-05 | `gui/control/_tools.py` `MotorDataFrame.set_data` | Slice assignment on a list that starts empty, with swapped motor indices. | Motor 0 bytes get overwritten (`[2,2,2,2]` instead of 8 bytes). |
| B-06 | `gui/main_window.py` `update_gui` | Motor 2 conversion `/3.14*360`. | Dial 2 shows double the angle. |
| B-07 | `src/datamatrix/create_c_file.py` | Code runs at module level, paths depend on the working directory. | Importing the module rewrites `data.c` (or fails). |

## Technical debt / smells

- **Two apps** (`src/` and `gui/`) with duplicated math (`mixins.py` vs `robot_mixins.py`,
  `circle.py` vs `find_circle_intersections`).
- `RobotGUI` assigns `self.layout`, which hides `QWidget.layout()`. It also calls `show()` in its constructor.
- `appSettings` (window size) is defined but unused. `robotSettings` is a dataclass used as a
  mutable config holder.
- `from ..logger import *` and the import order that `src/__init__.py` depends on.
- `get_limits()` is only correct when l2 == l4, and it uses a hardcoded 628 samples.
- Empty files: `src/communication/com.py`, `src/gui/motor_dial.py`.
- Leftovers: `gui/temp.py`, `gui/mechanics/test.py`, `gui/mechanics/drawer.py` (matplotlib).
- `requirements.txt` is **UTF-16**, so git shows it as binary. It mixes runtime packages with
  linters, includes `pywin32` (breaks `pip install` on the Raspberry Pi), and has unused
  packages (`scipy`, `PyYAML`, `matplotlib`, `mpmath`, `click`).
- No `pyproject.toml` or pytest config. Each test file edits `sys.path` itself.
- Units mix: mm in the GUI, radians in `Robot`, degrees in legacy CAN, steps in the CSV.
  No single conversion point.
