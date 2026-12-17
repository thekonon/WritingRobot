# 02 – Structure

## Folder map

```
1_ControlApp/
├── main.py                     Entry point: load config → RobotGUI → show()
├── config.yaml                 User settings (robot geometry, motors, CAN, window)
├── requirements.txt            Runtime deps (UTF-8): PySide6, pyqtgraph, numpy, python-can, PyYAML
├── requirements-dev.txt        + pytest, black, flake8, mypy, types-PyYAML
├── pyproject.toml              pytest config (pythonpath = ".", testpaths = "test")
├── .gitignore                  logs/
├── docs/                       ← you are here
│   └── mechanics/Main_scheme.dft   Solid Edge drawing of the mechanism
│
├── src/
│   ├── __init__.py             exports Config, load_config, Robot, RobotGUI
│   ├── config.py               frozen dataclasses AppConfig/RobotConfig/MotorConfig/CanConfig + load_config()
│   ├── logger.py               get_logger() – shared "RobotGUI" logger → console + logs/log.log
│   ├── mechanics/
│   │   ├── robot.py            Robot: inverse/forward kinematics, points for drawing, workspace curve
│   │   ├── mixins.py           RobotCalculationMixin: law of cosines, atan2 in [0,2π), circle intersection
│   │   └── circle.py           Circle: intersection of two circles (returns both points)
│   ├── gui/
│   │   ├── gui.py              RobotGUI (QMainWindow): layout, creates Robot + widgets
│   │   ├── drawing_widget.py   DrawingWidget: pyqtgraph canvas, mouse follow mode
│   │   ├── control_panel.py    ControlPanelFactory → buttons panel / knobs panel (NOT wired, P-06)
│   │   └── motor_dial.py       MotorDial(QDial): emits value while dragging (ported, not used yet)
│   ├── communication/
│   │   ├── can_handler.py      CANCommunicationHandler + MotorDataFrame (ported interim version)
│   │   └── encoding.py         Calculations: angle [deg] → 4 CAN bytes (ported interim format)
│   └── datamatrix/
│       ├── MotorCAN.csv        CAN message matrix (single source of truth for the protocol)
│       ├── create_c_file.py    CSV → data.c generator with validation (run as a script)
│       └── data.c              generated C table (for firmware, not yet used there)
│
└── test/
    ├── test_robot.py           IK, FK, state safety, tip closure, workspace curve
    ├── test_circle.py          Circle intersection
    ├── test_config.py          config.yaml loading and validation
    ├── test_can_handler.py     frame layout, sending over python-can's virtual bus
    ├── test_encoding.py        angle → byte encoders
    └── test_datamatrix.py      CSV validation, data.c up to date
```

The legacy `gui/` package was removed in P-01. Its CAN handler, encoders, and `MotorDial`
now live in `src/`. Git history keeps the rest (`git log -- 03_SW/1_ControlApp/gui`).

## Module dependencies

```mermaid
flowchart TD
    main[main.py] --> init[src/__init__.py]
    init --> config[config.py]
    init --> gui_gui[gui/gui.py]
    init --> mech_robot[mechanics/robot.py]
    gui_gui --> cp[gui/control_panel.py]
    gui_gui --> dw[gui/drawing_widget.py]
    gui_gui --> config
    dw --> mech_robot
    mech_robot --> mixins[mechanics/mixins.py]
    mech_robot --> circle[mechanics/circle.py]
    mech_robot --> config
    comm[communication/can_handler.py] --> config
    comm -.-> enc[communication/encoding.py]
    logger[logger.py]
    gui_gui & dw & mech_robot & comm --> logger
```

Every module imports what it needs by its full relative path, for example
`from ..mechanics.robot import Robot`. Nothing depends on the import order in `src/__init__.py`.
`communication` is not imported by the GUI yet.

## Runtime flow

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
        DW->>R: set_end_point((x, y))
        alt reachable
            R->>R: _solve() → commit end point + angles
            DW->>DW: draw_robot()
        else ValueError (out of reach)
            R-->>DW: state unchanged
            DW->>DW: draw_robot(unreachable_target) → old pose + red ✖
        end
    end
```

Startup: `main()` calls `load_config()` and then `RobotGUI(config)`. The window builds its
layout, creates `Robot(config.robot)`, and draws the static items once (`_draw_limits`: singular
boundary and reach circles) and then the initial pose. `main()` calls `show()`.

`DrawingWidget` keeps two kinds of plot items. **Static** items (limits) are drawn once.
**Dynamic** items (`dynamic_items`: links, elbow circles, ✖) are cleared and redrawn on every pose change.

## Key classes – where to change what

| I want to… | Change |
|------------|--------|
| Change arm lengths / start point / window size | `config.yaml` (defaults: `src/config.py`) |
| Add a new setting | add a field to the matching dataclass in `src/config.py`, then use it via `config.<section>.<field>` |
| Change the view range / colours | `src/gui/drawing_widget.py` → `__init__` (`setXRange/setYRange`), `plot_line`, `plot_circle` |
| Change IK (elbow configuration) | `src/mechanics/robot.py` → `_solve` (signs of `alfa`/`beta`) |
| Change FK solution branch | `src/mechanics/mixins.py` → `find_circle_intersections` (picks higher `y`, see B-08) |
| Add a control panel type | `src/gui/control_panel.py` → `ControlPanelTypes` + `ControlPanelFactory.create` |
| Change the CAN protocol | `src/datamatrix/MotorCAN.csv`, then `python src/datamatrix/create_c_file.py` |
