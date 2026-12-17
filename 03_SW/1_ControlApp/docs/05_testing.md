# 05 – Testing

Run from `03_SW/1_ControlApp`:

```powershell
.venv\Scripts\python -m pytest -q
```

Result on 2026-12-17: **39 passed in 0.8 s**.

## Test files

| File | Target | Covers |
|------|--------|--------|
| `test/test_robot.py` | `src.mechanics.robot.Robot` | constructor overrides, IK angles for 7 poses (±4 %), `ValueError` for 4 invalid inputs |
| `test/test_circle.py` | `src.mechanics.circle.Circle` | intersecting, tangent, disjoint, nested, coincident circles |
| `test/test_calculations.py` | `gui.mechanics.robot.Robot` (legacy) | property setters, IK for 12 poses, `get_motor_angles`, speed, `set_phi_1` |
| `test/test_helpers.py` | `gui.control._helpers.Calculations` (legacy) | `map_value`, `value_to_hex`, `value_to_hex_2` encodings |

Each test file adds the project root to `sys.path` by hand. There is no `pytest.ini` or
`pyproject.toml`.

## Gaps

- `src.Robot.set_motor_angles` (forward kinematics) is not tested. Its tests are commented out
  in `test_robot.py`, and they were written against mocks with wrong expectations.
- `get_points()` closure (left tip == right tip) is not tested. Such a test would catch B-02.
- State after a failed `set_end_point` is not tested. Such a test would catch B-01.
- `get_limits()` is not tested.
- No GUI tests (would need `pytest-qt`), and no CAN tests (python-can offers a `virtual`
  bus that works on Windows).
- Half of the suite tests the legacy `gui/` package. Retiring it (P-01) means porting the
  tests that are still meaningful (encoders) and deleting the rest.
