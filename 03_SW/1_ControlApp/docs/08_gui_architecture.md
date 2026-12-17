# 08 – GUI architecture

This document explains **how** the GUI in `src/gui/` is built and **why**, so you can
change it confidently and reuse the ideas elsewhere. Each section names the pattern,
shows where it lives in the code, and says what problem it solves.

```
src/gui/
├── app.py              Composition root: creates and connects everything
├── view_model.py       RobotViewModel + Pose + LinkState (state & logic, no widgets)
├── motor_link.py       MotorLink interface + CanMotorLink (hardware boundary)
├── main_window.py      Layout, status bar, shortcuts, theme switching
├── sidebar.py          Cards: connection, pen position, motors, drawing options
├── theme.py            Design tokens (colours) + stylesheet generator
├── canvas/
│   ├── transform.py    ViewTransform: world mm ↔ screen px (pure Python)
│   ├── workspace.py    Reachable area & singularity as QPainterPaths
│   └── robot_canvas.py RobotCanvas: layered QPainter rendering + mouse/keyboard input
└── widgets/
    ├── angle_dial.py   AngleDial: custom-painted motor dial
    └── basic.py        Card, ToggleSwitch, StatusDot
```

## 1. MVVM: Model – View – ViewModel

```mermaid
flowchart LR
    subgraph View["Views (widgets)"]
        C[RobotCanvas]
        S[Sidebar]
        W[MainWindow<br/>status bar]
    end
    VM["RobotViewModel<br/>(single source of truth)"]
    M["Robot<br/>(model: pure math)"]
    L["MotorLink<br/>(hardware)"]
    C -- "move_pen_to(), nudge()" --> VM
    S -- "set_motor_angles(), set_ink(), connect_link()" --> VM
    VM -- "set_end_point() / set_motor_angles()" --> M
    VM -- "send_motor_angles() ≤ 50 Hz" --> L
    VM == "poseChanged, targetChanged,<br/>trailPointAdded, linkStateChanged" ==> C & S & W
```

| Layer | Class | Knows about | Does **not** know about |
|-------|-------|-------------|------------------------|
| Model | `Robot` (`src/mechanics`) | geometry, kinematics | Qt, widgets, CAN |
| ViewModel | `RobotViewModel` | the model, the `MotorLink` interface, what state the UI needs | widgets, pixels, colours |
| View | `RobotCanvas`, `Sidebar`, `MainWindow` | how to draw and read input; the ViewModel's methods & signals | the math, CAN, each other |

**The rule that makes it work: data flows in one direction.**

```
user input → View calls a ViewModel method → Model validates → ViewModel emits a signal → every View redraws
```

Example: you drag the pen. The canvas does **not** update the dials. It only calls
`vm.move_pen_to(point)`. The ViewModel runs IK and emits `poseChanged(pose)`. The canvas, the
dials, the X/Y inputs and the status bar all react to that one signal. Turn a dial, and
the same signal brings the canvas along. No view ever needs a reference to another view,
which is why adding a new panel is easy: connect it to the signals and you're done.

*Why not let widgets talk directly?* With 4 views that all show the pose, direct
connections would need up to 12 links between them, and you would have to guard against
update loops (dial → canvas → dial → …). With a hub that owns the state, it's 4 links and no loops.

`Pose` is a frozen dataclass: a snapshot that views can read but never change. Views
never get a mutable reference to the robot's internal state.

## 2. Qt signals & slots: the "wires"

A `Signal` is a typed event a `QObject` can emit. Anything can connect a function (a
"slot") to it:

```python
class RobotViewModel(QObject):
    poseChanged = Signal(object)          # declares the event
    ...
    self.poseChanged.emit(self._pose)     # fires it

vm.poseChanged.connect(canvas._on_pose_changed)   # subscribes
```

The emitter doesn't know who listens. This is the *observer pattern*, built into Qt. In this
app all connections are made either in a widget's own constructor (it subscribes to the
ViewModel) or in `MainWindow._wire()` (view-only options such as "fit view" or "show
singularity", which go from the sidebar to the canvas without touching the robot state).

## 3. Dependency inversion & the composition root

The ViewModel needs to send angles to the robot, but it must not depend on python-can:
- tests must run without a CAN bus
- P-05 will replace the interim protocol

So `motor_link.py` defines a small **interface** using `typing.Protocol`:

```python
class MotorLink(Protocol):
    description: str
    is_connected: bool
    def open(self) -> None: ...
    def close(self) -> None: ...
    def send_motor_angles(self, angle_1: float, angle_2: float) -> None: ...
```

Any class with those members fits: `CanMotorLink` (real, interim CAN format) or `FakeLink`
in the tests, which just records the frames. The concrete choice is made in exactly one
place, `app.py → create_main_window()`. That place is the **composition root**. When P-05 is
done, only that one line changes.

## 4. Custom painting with QPainter (why pyqtgraph is gone)

pyqtgraph is excellent for *plots*, meaning axes, data series and auto-ranging. This app needs a
*drawing surface* instead: a mechanical diagram, real-unit zoom, a shaded workspace, and
direct manipulation. A plain `QWidget` with `paintEvent()` and `QPainter` gives full
control and removes two dependencies (pyqtgraph, numpy).

### World vs. screen coordinates (`canvas/transform.py`)

The robot lives in **millimetres with y pointing up**. The screen uses **pixels with y pointing
down**. `ViewTransform` is the camera between them:

```
screen_x = width/2  + (x - center_x) * scale
screen_y = height/2 - (y - center_y) * scale        ← minus sign flips y
```

- **Zoom about the cursor**: remember the world point under the mouse, change the scale,
  then move the centre so that the same world point is under the mouse again (`zoom_at`).
- **Pan**: shift the centre by the mouse delta divided by the scale.
- It is pure Python, so it is unit-tested without Qt (`test_view_transform.py`).

For shapes defined in mm (workspace, ink), the canvas hands the transform to Qt as a
`QTransform(scale, 0, 0, -scale, dx, dy)` and draws them in world coordinates. Those pens
are **cosmetic** (`pen.setCosmetic(True)`): their width stays in pixels at any zoom.
Labels and handles are drawn in screen coordinates, so text is never mirrored or scaled.

### Layered rendering with a cache

| Layer | Content | Redrawn when |
|-------|---------|--------------|
| static (cached `QPixmap`) | background, grid, axes, labels, workspace, singularity, legend | zoom, pan, resize, theme, layer toggle |
| ink | trail `QPainterPath`, grown point by point | every frame (one path, cheap) |
| robot | links, joints, angle arcs, pen glow | every frame (≈ 20 shapes) |
| overlay | out-of-reach marker, hover read-out | every frame |

While you drag the pen, Qt only blits one pre-rendered image and draws a few shapes on top
of it. The cache is created at the screen's device pixel ratio, so it stays sharp on HiDPI
displays. Qt also **coalesces** `update()` calls: 10 mouse events between two frames still
cause a single repaint.

### Geometry instead of sampling (`canvas/workspace.py`)

The reachable area is exactly where both arms satisfy the triangle inequality:
`|l1−l2| ≤ |M| ≤ l1+l2` and `|l3−l4| ≤ |M−B| ≤ l3+l4`. That is the intersection of two
annuli. `QPainterPath` supports boolean operations (`subtracted`, `intersected`), so the
shape is computed once, exactly, in microseconds. It is the same rule IK uses, so the
shading never disagrees with the robot.

## 5. Interaction design decisions

| Decision | Why |
|----------|-----|
| **Press and drag** moves the pen (your choice) | Direct manipulation. Grabbing the pen tip keeps the grab offset, so the pen doesn't jump to the cursor. |
| **Clamping**: out-of-reach drags slide along the boundary | Bisection on the segment from the pen to the target finds the furthest reachable point (24 steps ≈ 1e-5 of the length). It feels like a wall instead of a dead stop. A red ✖ and a dashed line show where you were aiming. |
| Right/middle drag or Space+drag pans, the wheel zooms around the cursor, F (or right double-click) fits | Conventions from CAD and drawing tools. |
| Arrows nudge 1 mm (Shift 10 mm, Alt 0.1 mm) | Precise positioning without typing. |
| Dial: 0° = +X, counter-clockwise positive | The same convention as the kinematics. The dial looks like the motor seen from above. |
| Rejected input **flashes red** and snaps back | Instant, non-modal feedback. No dialogs to click away. |
| Ink trail ("pen down") | It's a writing robot: you can preview what a motion would draw. |
| Zoom shown as % of real size | 100 % means 1 mm of robot = 1 mm on your monitor (from the screen DPI). |
| Theme and window size are remembered (`QSettings`) | The app reopens the way you left it. `config.yaml` only sets the first-start defaults. |

## 6. Throttling the bus

Mouse events can arrive at 100–1000 Hz. The CAN bus runs at 125 kbit/s, and the MCU should get
fewer, meaningful targets (Q4). The ViewModel uses a **trailing throttle**:

```
pose changes ─┬─ send immediately if nothing was sent in the last 20 ms
              └─ otherwise only remember it as "pending"
timer (20 ms) ─── send the newest pending pose (older ones are dropped)
```

The result is at most 50 frames/s, and the *last* position is always sent, so the robot
ends exactly where the pen on the screen stopped. `test_sending_is_throttled_and_sends_latest`
checks this.

## 7. Theming with design tokens

`theme.py` defines a `Theme` dataclass of named colours (`surface`, `accent`, `arm_left`, …),
the *design tokens*, with `DARK` and `LIGHT` instances. Two consumers read it:
- `build_stylesheet(theme)` generates the Qt stylesheet (QSS, CSS-like) for standard widgets.
- Custom-painted widgets call `theme.color("accent", alpha)` in their `paintEvent`.

Switching the theme means calling `set_theme()` on every widget, followed by a repaint. To restyle the app,
edit the token values. To add a colour, add a field to `Theme` and give it a value in both themes.

QSS can target widgets by object name (`#Card`, `QPushButton#Primary`) or by dynamic property
(`QDoubleSpinBox[invalid="true"]`). After changing a property at runtime, call
`style().unpolish(w); style().polish(w)` so Qt re-evaluates the selector (see `_flash_invalid`).

## 8. Custom widgets: how to write one

`AngleDial` and `ToggleSwitch` follow the same recipe:
1. Subclass `QWidget` (or `QAbstractButton` for checkable things, which gives you `toggled`,
   keyboard focus and accessibility for free).
2. Keep a little state (`_angle`, `_position`) and call `self.update()` when it changes.
3. Draw everything in `paintEvent` with `QPainter` (antialiasing on).
4. Handle `mousePressEvent`/`mouseMoveEvent`/`wheelEvent`/`keyPressEvent`.
5. Emit a signal **only for user input** (`angleEdited`). The programmatic setter
   (`setAngle`) stays silent, which prevents feedback loops with the ViewModel.
6. Animate with `QVariantAnimation`: it interpolates a number over time and calls you back
   (the switch knob, the dial's red flash, the "fit view" camera move).

## 9. Testing a GUI

- **Pure logic** (`ViewTransform`, `Robot`) is tested like any Python code.
- **The ViewModel** is a `QObject` without widgets. It is tested by calling its methods and
  recording signals (`test_view_model.py`). `QTest.qWait()` runs the event loop so the throttle
  timer can fire.
- **Real widgets** are tested headless with `QT_QPA_PLATFORM=offscreen` (`test/conftest.py`).
  `QTest.mousePress/mouseMove/keyClick` simulate the user (`test_gui.py`).
- `create_main_window(config, settings, link)` accepts a temporary settings file and a fake
  link, so tests never touch your real preferences or a bus. This is the composition root
  paying off.

## Recipes

| Task | Where |
|------|-------|
| Add a new robot action (e.g. "go home") | method on `RobotViewModel` that calls the model and `_commit_pose()`, plus a button in `Sidebar` that calls it |
| Show a new value | subscribe to `vm.poseChanged` in the widget that shows it |
| Add a canvas layer | paint it in `RobotCanvas`: static → `_static_layer`, moving → `paintEvent` |
| Add a view toggle | `ToggleSwitch` in `Sidebar` → emit `layerToggled(name, on)` → handle it in `RobotCanvas.set_layer_visible` |
| Replace the CAN protocol (P-05) | new class with the `MotorLink` members, then change one line in `app.py` |
| Add a keyboard shortcut | `MainWindow._build_shortcuts` |
