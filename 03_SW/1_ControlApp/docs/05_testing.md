# 05 – Testing

Run from `03_SW/1_ControlApp`:

```powershell
.venv\Scripts\python -m pytest -q
```

Result on 2026-12-17: **117 passed in ~4 s**, GUI included.

`pyproject.toml` sets `pythonpath = ["."]` and `testpaths = ["test"]`. `test/conftest.py` sets
`QT_QPA_PLATFORM=offscreen`, so the GUI tests run without opening windows (also in CI or on
a headless Pi) and provide a session-wide `qapp` fixture.

## Test files

| File | Target | Covers |
|------|--------|--------|
| `test_robot.py` | `Robot` | IK angles for 7 poses, invalid configs, unreachable start points, angles in [0, 2π), state unchanged after failed calls (B-01), arm tips meet on a 5 mm grid (B-02), **FK↔IK round trip everywhere** (B-08), rejection of other working modes, singular curve is correct (P-12) |
| `test_circle.py` | `Circle` | intersecting, tangent, disjoint, nested, coincident circles |
| `test_config.py` | `src.config` | defaults, partial override, typos and bad values rejected, repo `config.yaml` loads, immutability |
| `test_can_handler.py` | `src.communication.can_handler` | frame layout (B-05), validation, real send over python-can's `virtual` bus |
| `test_encoding.py` | `src.communication.encoding` | `map_value`, `value_to_hex`, `value_to_hex_2` |
| `test_datamatrix.py` | `create_c_file.py` | repo CSV valid (with max-value semantics, Q5), `data.c` up to date, 7 kinds of bad rows rejected with their line number |
| `test_view_transform.py` | `ViewTransform`, `nice_step` | round trip, y-up, zoom keeps the point under the cursor, zoom clamping, pan, fit, 1-2-5 grid steps |
| `test_view_model.py` | `RobotViewModel` (with `FakeLink`) | pose signal, clamping to the boundary, no-clamp mode, FK round trip, rejected angles, ink trail (min step, clear), nudge, connect errors, **throttle sends at most every 20 ms and always the newest pose** |
| `test_motion.py` | `PenSmoother`, `MotionRecorder` | smoothing off = direct, 63 % of the way after τ, frame-rate independence, release at the edge, clamping; recording captures poses/ink/time, replay timing, speed, loop, user input stops replay, save/load round trip, geometry warning, 6 kinds of bad files rejected |
| `test_gui.py` | `MainWindow` and all widgets | drag moves the pen, grabbing the tip doesn't jump, right-drag pans, keyboard nudge, dial keys turn motor 1, X/Y inputs (incl. rejection), connect button, theme toggle remembered, canvas renders and the ink path is complete, smoothed drag glides to the mouse, record → play 4× → save → clear → open |

## Techniques used

- **Fakes instead of hardware:** `FakeLink` implements the `MotorLink` interface and records
  sent angles. `create_main_window(config, settings, link)` accepts it, plus a temporary
  `QSettings` file, so tests never touch your preferences.
- **Signal recording:** `collect(vm.poseChanged)` returns a list that fills up as signals fire.
- **Event loop in tests:** `QTest.qWait(ms)` lets timers (throttle) run.
- **Fake clock:** `PenSmoother` and `MotionRecorder` take a `clock` callable (default
  `time.perf_counter`). `test_motion.py` passes a `FakeClock` and calls `_tick()` itself, so
  timing tests are exact and instant. (Lesson learned: `time.monotonic` ticks only every ~16 ms
  on Windows, which made the smoother think it was stuck.)
- **Waiting for a condition:** PySide6 has no `QTest.qWaitFor`; `test_gui.py` has a small
  `wait_until(condition, timeout_ms)` helper.
- **Simulated input:** `QTest.mousePress / mouseMove / keyClick` against the real widgets.

## Gaps

- No pixel-level visual regression tests. Screenshots were checked by hand (dark and light themes,
  1280×820 and 800×480).
- No tests of `CanMotorLink` with `socketcan` (needs the Raspberry Pi).
