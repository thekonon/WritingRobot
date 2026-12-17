# 02 – Structure

## Folder map

```
1_ControlApp/
├── main.py                     Entry point → src.RobotGUI
├── requirements.txt            Pinned deps (UTF-16 encoded! runtime + dev tools mixed)
├── docs/                       ← you are here
│
├── src/                        ★ CURRENT application (the one main.py runs)
│   ├── __init__.py             exports Robot, RobotGUI  (import order matters, see below)
│   ├── constants.py            appSettings, robotSettings (arm lengths, start point)
│   ├── logger.py               get_logger() – shared "RobotGUI" logger
│   ├── mechanics/
│   │   ├── robot.py            Robot: inverse/forward kinematics, points for drawing, workspace curve
│   │   ├── mixins.py           RobotCalculationMixin: law of cosines, atan2 in [0,2π), circle intersection
│   │   └── circle.py           Circle: intersection of two circles (returns both points)
│   ├── gui/
│   │   ├── gui.py              RobotGUI (QMainWindow): layout, creates Robot + widgets
│   │   ├── drawing_widget.py   DrawingWidget: pyqtgraph canvas, mouse follow mode
│   │   ├── control_panel.py    ControlPanelFactory → buttons panel / knobs panel (NOT wired)
│   │   └── motor_dial.py       (empty file)
│   ├── communication/
│   │   └── com.py              (empty file – CAN layer not ported yet)
│   └── datamatrix/
│       ├── MotorCAN.csv        CAN message matrix (single source of truth for the protocol)
│       ├── create_c_file.py    CSV → data.c generator (runs on import!)
│       └── data.c              generated C table (for firmware, not yet used there)
│
├── gui/                        ⚠ LEGACY application (not launched, still tested)
│   ├── main_window.py          MainWindow: QGraphicsView canvas + 2 MotorDials + Connect buttons
│   ├── graphics.py             GridGraphicsView (zoom/pan), MyGraphicsScene (mouse), Drawer
│   ├── motor_dial.py           MotorDial(QDial) emitting value while dragging
│   ├── constants.py            other default lengths (80, 90, 100, 110, 50)
│   ├── _logger_settings.py     handler factories
│   ├── temp.py                 Qt layout scratch example
│   ├── control/
│   │   ├── _tools.py           CANCommunicationHandler (python-can, socketcan), MotorDataFrame
│   │   └── _helpers.py         Calculations: angle → CAN bytes encoders
│   └── mechanics/
│       ├── robot.py            Robot (property-based API: r_m, phi, l1..l5)
│       ├── robot_mixins.py     same math mixin as src + RobotPropertiesMixin
│       ├── drawer.py           matplotlib drawer (unused)
│       ├── test.py             matplotlib plot scratch script
│       ├── settings.yaml       arm lengths/start point (NOT read by any code)
│       └── Scheme/Main_scheme.dft  Solid Edge drawing of the mechanism
│
└── test/
    ├── test_robot.py           → src.mechanics.robot
    ├── test_circle.py          → src.mechanics.circle
    ├── test_calculations.py    → gui.mechanics.robot   (legacy)
    └── test_helpers.py         → gui.control._helpers  (legacy)
```

## Two parallel applications

The repository holds two generations of the same app. They do **not** share code.

| Concern | `src/` (current) | `gui/` (legacy) |
|---------|------------------|-----------------|
| Launched by `main.py` | ✅ | ❌ |
| Canvas | pyqtgraph `PlotWidget`, fixed view, grid | `QGraphicsView`, wheel zoom, right-drag pan |
| Mouse | click toggles follow mode | left drag moves the pen tip |
| Motor control widgets | 2 `QDial` (0–100), not connected | 2 `MotorDial` (0–360°), drive motor 1 only (`set_phi_2` is a stub) |
| Robot API | methods: `set_end_point`, `set_motor_angles`, `get_points` | properties: `r_m`, `phi`, `l1..l5`; `set_phi_1` |
| Forward kinematics | `set_motor_angles` (both motors) | `set_phi_1` only |
| CAN | none | `CANCommunicationHandler`, Linux socketcan only |
| Default lengths | 100, 100, 100, 100, 50 | 80, 90, 100, 110, 50 |
| Logging | shared singleton logger | new handlers added on every `Robot()` (duplicate lines) |

The useful parts of `gui/` that `src/` lacks are the **CAN handler**, the **angle encoders**,
the **zoom/pan canvas**, and **`MotorDial`**. Proposal P-01 consolidates both into `src/`.

## Module dependencies (`src`)

```mermaid
flowchart TD
    main[main.py] --> init[src/__init__.py]
    init --> mech_robot[mechanics/robot.py]
    init --> gui_gui[gui/gui.py]
    gui_gui --> cp[gui/control_panel.py]
    gui_gui --> dw[gui/drawing_widget.py]
    gui_gui --> logger[logger.py]
    dw --> mech_robot
    dw --> logger
    mech_robot --> mixins[mechanics/mixins.py]
    mech_robot --> circle[mechanics/circle.py]
    mech_robot --> consts[constants.py]
    mech_robot --> logger
```

`src/__init__.py` imports `Robot` **before** `RobotGUI`, because `src/gui/*.py` does
`from .. import Robot`. If you swap those two lines, the imports become circular and fail.

## Runtime flow (`src`)

```mermaid
sequenceDiagram
    participant U as User
    participant DW as DrawingWidget
    participant R as Robot
    U->>DW: left click (sigMouseClicked)
    DW->>DW: is_mouse_pressed = !is_mouse_pressed
    U->>DW: mouse move (sigMouseMoved)
    alt follow mode on
        DW->>DW: map scene px → plot mm (ViewBox.mapSceneToView)
        DW->>R: set_end_point([x, y])
        R->>R: _recalculate() → _internal_angles (IK)
        DW->>R: get_points()
        DW->>DW: clear lines/circles, plot 4 links + 2 elbow circles
    end
```

Startup: `RobotGUI.__init__` creates the `DrawingWidget`, builds the layout and calls
`show()`. It then creates `Robot()` (defaults from `constants.robotSettings`), and
`set_robot()` draws the static limits once (`_draw_limits`). `draw_robot()` draws the
initial pose.

## Key classes – where to change what

| I want to… | Change |
|------------|--------|
| Change arm lengths / start point | `src/constants.py` → `robotSettings` (or pass `Robot(lengths=…, initial_position=…)`) |
| Change window size/title | `src/gui/gui.py` → `RobotGUI._create_app` (`appSettings` exists but is unused) |
| Change the view range / colours | `src/gui/drawing_widget.py` → `__init__` (`setXRange/setYRange`), `plot_line`, `plot_circle` |
| Change IK (elbow configuration) | `src/mechanics/robot.py` → `_recalculate` (signs of `alfa`/`beta`) |
| Change FK solution branch | `src/mechanics/mixins.py` → `find_circle_intersections` (picks higher `y`) |
| Add a control panel type | `src/gui/control_panel.py` → `ControlPanelTypes` + `ControlPanelFactory.create` |
| Change the CAN protocol | `src/datamatrix/MotorCAN.csv`, then regenerate `data.c` |
