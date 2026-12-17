# 05 – Testing

Run from `03_SW/1_ControlApp`:

```powershell
.venv\Scripts\python -m pytest -q
```

Result on 2026-12-17: **178 passed in ~13 s, 100 % line coverage of `src/`**, GUI included.

## Coverage

```powershell
.venv\Scripts\python -m pytest --cov                        # table with missing line numbers
.venv\Scripts\python -m pytest --cov --cov-report=html      # browsable report in htmlcov\index.html
```

`pytest-cov` is in `requirements-dev.txt`; its settings are in `pyproject.toml`
(`[tool.coverage.*]`: measure `src`, show missing lines). `.coverage` and `htmlcov/` are git-ignored.
Two kinds of lines are excluded on purpose, everything else is executed by a test:

| Excluded | Why |
|----------|-----|
| `if __name__ == "__main__":` blocks | script entry points; the `main()` they call is tested |
| `encoding.py` `if after_decimal > 2**8` | can never be true (the value is at most 99), marked `# pragma: no cover` |

100 % line coverage means every line ran, not that every case is checked. Keep asserting
behaviour, not just calling code.

`pyproject.toml` sets `pythonpath = ["."]` and `testpaths = ["test"]`. `test/conftest.py` sets
`QT_QPA_PLATFORM=offscreen`, so the GUI tests run without opening windows (also in CI or on
a headless Pi) and provide a session-wide `qapp` fixture.

## Test files

| File | Target | Covers |
|------|--------|--------|
| `test_robot.py` | `Robot` | IK angles for 7 poses, invalid configs, unreachable start points, angles in [0, 2π), state unchanged after failed calls (B-01), arm tips meet on a 5 mm grid (B-02), **FK↔IK round trip everywhere** (B-08), rejection of other working modes, singular curve is correct (P-12) |
| `test_mixins.py` | `RobotCalculationMixin` | atan2 range and error, point-in-circles, circle intersection (incl. no solution) |
| `test_motor_link.py` | `CanMotorLink` | angles sent over the virtual bus, socketcan-on-Windows hint, bus errors → `ConnectionError` |
| `test_circle.py` | `Circle` | intersecting, tangent, disjoint, nested, coincident circles |
| `test_config.py` | `src.config`, `0_Settings/generate.py` | defaults, partial override, typos and bad values rejected, repo `settings.yaml` loads, immutability; `settings.h` matches `settings.yaml`, generator rejects bad values |
| `test_can_handler.py` | `src.communication.can_handler` | frame layout (B-05), validation, real send over python-can's `virtual` bus |
| `test_encoding.py` | `src.communication.encoding` | `map_value`, `value_to_hex`, `value_to_hex_2` |
| `test_datamatrix.py` | `create_c_file.py` | repo CSV valid (with max-value semantics, Q5), `data.c` up to date, 7 kinds of bad rows rejected with their line number |
| `test_workspace.py` | `reachable_area` | inner hole when l1 ≠ l2 |
| `test_view_transform.py` | `ViewTransform`, `nice_step` | round trip, y-up, zoom keeps the point under the cursor, zoom clamping, pan, fit, 1-2-5 grid steps |
| `test_view_model.py` | `RobotViewModel` (with `FakeLink`) | pose signal, clamping to the boundary, no-clamp mode, FK round trip, rejected angles, ink trail (min step, clear), nudge, connect errors, **throttle sends at most every 20 ms and always the newest pose** |
| `test_motion.py` | `PenSmoother`, `MotionRecorder` | smoothing off = direct, 63 % of the way after τ, frame-rate independence, release at the edge, clamping; recording captures poses/ink/time, replay timing, speed, loop, user input stops replay, save/load round trip, geometry warning, 6 kinds of bad files rejected |
| `test_gui.py` | `MainWindow` and all widgets | drag moves the pen, grabbing the tip doesn't jump, right-drag pans, keyboard nudge, dial keys turn motor 1, X/Y inputs (incl. rejection), connect button, theme toggle remembered, canvas renders and the ink path is complete, smoothed drag glides to the mouse, record → play 4× → save → clear → open; wheel / `+` `-` zoom, animated fit, right double-click, Space-pan, Alt-nudge, hover label, out-of-reach target, smoothing string, layer switches, dial mouse/wheel/keys/hover, rejected dial angle flashes, geometry and settings restored, broken settings fall back, save/open with a faked file dialog, `run()` |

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
- **Faking the outside world with `monkeypatch`:** `QFileDialog` is replaced by a small class that
  returns a prepared path, the `os` module in `can_handler` by a `FakeOs` that records the
  `sudo ip link` commands, `can.interface.Bus` by a `FakeBus`. Nothing real is opened or run.
- **Events QTest can't send:** wheel, enter and leave events are built by hand (`QWheelEvent`,
  `QEnterEvent`, `QEvent(Leave)`) and delivered with `QApplication.sendEvent`.
- **Waiting for a condition:** PySide6 has no `QTest.qWaitFor`; `test_gui.py` has a small
  `wait_until(condition, timeout_ms)` helper.
- **Simulated input:** `QTest.mousePress / mouseMove / keyClick` against the real widgets.

## Gaps

- No pixel-level visual regression tests. Screenshots were checked by hand (dark and light themes,
  1280×820 and 800×480).
- No tests of `CanMotorLink` with `socketcan` (needs the Raspberry Pi).
