# 02 – Structure

## Folder map

```
1_ControlApp/
├── main.py                     Entry point: load_config() → src.gui.run()
│                               (settings: 03_SW/0_Settings/settings.yaml, shared with the firmware)
├── requirements.txt            Runtime deps (UTF-8): PySide6, python-can, PyYAML
├── requirements-dev.txt        + pytest, black, flake8, mypy, types-PyYAML
├── pyproject.toml              pytest config (pythonpath = ".", testpaths = "test")
├── .gitignore                  logs/
├── docs/                       ← you are here
│   └── mechanics/Main_scheme.dft   Solid Edge drawing of the mechanism
│
├── src/
│   ├── __init__.py             exports Config, load_config, Robot
│   ├── config.py               frozen dataclasses AppConfig/RobotConfig/MotorConfig/CanConfig + load_config()
│   ├── logger.py               get_logger() – shared "RobotGUI" logger → console + logs/log.log
│   ├── mechanics/              MODEL – pure math, no Qt
│   │   ├── robot.py            Robot: inverse/forward kinematics, points for drawing, singular curve
│   │   ├── mixins.py           law of cosines (with rounding tolerance), atan2 in [0,2π), circle intersection
│   │   └── circle.py           Circle: intersection of two circles (returns both points)
│   ├── gui/                    VIEWMODEL + VIEWS – see 08_gui_architecture.md
│   │   ├── app.py              composition root: create_main_window(), run()
│   │   ├── view_model.py       RobotViewModel (state, signals, clamping, ink, CAN throttle), Pose, LinkState
│   │   ├── motor_link.py       MotorLink interface + CanMotorLink (interim CAN) + SerialMotorLink / RttMotorLink
│   │   ├── main_window.py      MainWindow: canvas + sidebar + status bar, shortcuts, theme
│   │   ├── sidebar.py          Sidebar: Connection / Pen position / Motors / Motion / Drawing cards
│   │   ├── smoothing.py        PenSmoother: frame-rate-independent exponential drag smoothing
│   │   ├── recording.py        MotionRecorder: record / replay / save / load pen motion (Sample, MotionState)
│   │   ├── theme.py            Theme tokens DARK/LIGHT + build_stylesheet()
│   │   ├── canvas/
│   │   │   ├── robot_canvas.py RobotCanvas: layered QPainter drawing, drag/pan/zoom/keys
│   │   │   ├── transform.py    ViewTransform (world mm ↔ screen px), nice_step()
│   │   │   └── workspace.py    reachable area (annuli intersection) & singularity paths
│   │   └── widgets/
│   │       ├── angle_dial.py   AngleDial: painted motor dial
│   │       └── basic.py        Card, ToggleSwitch, StatusDot
│   ├── communication/
│   │   ├── can_handler.py      CANCommunicationHandler + MotorDataFrame (interim)
│   │   ├── encoding.py         Calculations: angle [deg] → 4 CAN bytes (interim)
│   │   ├── stream_protocol.py  stream frames for UART/RTT (SOF, ID, DLC, payload, CRC-8), CSV payloads
│   │   └── motor_units.py      MotorUnits: arm angle [rad] ↔ absolute steps (config.motor)
│   └── datamatrix/
│       ├── MotorCAN.csv        CAN message matrix (single source of truth for the protocol)
│       ├── create_c_file.py    CSV → data.c generator with validation (run as a script)
│       └── data.c              generated C table (for firmware, not yet used there)
│
└── test/
    ├── conftest.py             headless Qt (QT_QPA_PLATFORM=offscreen) + qapp fixture
    ├── test_robot.py           IK, FK (incl. B-08), state safety, tip closure, singular curve
    ├── test_mixins.py          legacy math helpers (atan2, circle checks)
    ├── test_circle.py          Circle intersection
    ├── test_config.py          settings.yaml loading and validation, settings.h up to date
    ├── test_can_handler.py     frame layout, sending over python-can's virtual bus, socketcan setup (faked)
    ├── test_motor_link.py      CAN on the virtual bus, UART on loop://, RTT on a local socket, error messages
    ├── test_stream_protocol.py stream frames pinned to bytes produced by the firmware code, MotorUnits
    ├── test_encoding.py        angle → byte encoders
    ├── test_datamatrix.py      CSV validation, data.c up to date
    ├── test_view_transform.py  camera math
    ├── test_workspace.py       reachable area with an inner hole (l1 ≠ l2)
    ├── test_view_model.py      ViewModel logic with a FakeLink (clamp, ink, throttle, errors)
    ├── test_motion.py          PenSmoother and MotionRecorder with a fake clock (timing, speed, loop, files)
    └── test_gui.py             real widgets: drag, pan, keys, dial, inputs, connect, theme, render, smoothing, record/replay
```

## Layers and dependencies

```mermaid
flowchart TD
    main[main.py] --> app[gui/app.py<br/>composition root]
    app --> mw[gui/main_window.py]
    app --> vm[gui/view_model.py]
    app --> link[gui/motor_link.py]
    mw --> canvas[gui/canvas/*]
    mw --> sidebar[gui/sidebar.py]
    mw --> theme[gui/theme.py]
    sidebar --> widgets[gui/widgets/*]
    canvas & sidebar --> vm
    vm --> robot[mechanics/robot.py]
    vm -. MotorLink interface .-> link
    link --> comm[communication/*]
    robot --> mixins[mechanics/mixins.py] & circle[mechanics/circle.py]
    robot & comm --> config[config.py]
```

Rules that keep this tidy:
- `mechanics/` and `communication/` never import from `gui/`.
- Views (`canvas`, `sidebar`, `widgets`) never import `mechanics` math or `communication`. They
  go through the ViewModel. (`canvas/workspace.py` reads `Robot.lengths`/`get_limits()` once,
  to build the static shapes.)
- Only `app.py` picks the concrete `MotorLink`.

## Runtime flow

```mermaid
sequenceDiagram
    participant U as User
    participant C as RobotCanvas
    participant VM as RobotViewModel
    participant R as Robot
    participant S as Sidebar / status bar
    participant L as MotorLink
    U->>C: left-drag
    C->>VM: move_pen_to(world point)
    VM->>R: set_end_point()
    alt reachable
        R-->>VM: ok
    else ValueError
        VM->>VM: bisection → furthest reachable point, targetChanged(✖)
    end
    VM-->>C: poseChanged(Pose)
    VM-->>S: poseChanged(Pose) → dials, X/Y, status
    VM->>L: send_motor_angles() (if connected, ≤ 50 Hz, newest wins)
```

The dial path is the same, except it starts at `Sidebar → vm.set_motor_angles()` (FK).

## Key classes – where to change what

| I want to… | Change |
|------------|--------|
| Change arm lengths / start point / first-start window size or theme / motion limits | `03_SW/0_Settings/settings.yaml` (defaults: `src/config.py`), then `python 0_Settings/generate.py` for the firmware |
| Add a new setting | a field in the matching dataclass in `src/config.py`, then use `config.<section>.<field>` |
| Change colours | `src/gui/theme.py` (token values for `DARK` / `LIGHT`) |
| Change what the canvas draws | `src/gui/canvas/robot_canvas.py` (`_paint_*` methods) |
| Add a sidebar control | `src/gui/sidebar.py` (new card or row) + a method on `RobotViewModel` |
| Change IK (elbow configuration) | `src/mechanics/robot.py` → `_solve` (signs of `alfa`/`beta`) |
| Change FK branch selection | `src/mechanics/robot.py` → `_calculate_end_point` |
| Change the CAN protocol | `src/datamatrix/MotorCAN.csv` + regenerate; the sender is a `MotorLink` (P-05) |

More recipes are in [08_gui_architecture.md](08_gui_architecture.md#recipes).
