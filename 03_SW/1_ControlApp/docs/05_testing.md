# 05 – Testing

Run from `03_SW/1_ControlApp`:

```powershell
.venv\Scripts\python -m pytest -q
```

Result on 2026-12-17: **63 passed, 2 xfailed in ~1 s**.

`pyproject.toml` sets `pythonpath = ["."]` and `testpaths = ["test"]`, so tests simply
`import src...`, without any `sys.path` edits.

## Test files

| File | Target | Covers |
|------|--------|--------|
| `test_robot.py` | `src.mechanics.robot.Robot` | IK angles for 7 poses (±4 %), invalid configs, unreachable start points, angles in [0, 2π), **state unchanged after a failed `set_end_point`/`set_motor_angles`** (B-01), **arm tips meet everywhere on a 5 mm grid** (B-02), FK↔IK round trip, `set_motor_angles` with `None` and bad types, **workspace curve points are real singular poses inside the reach circles** (P-12) |
| `test_circle.py` | `src.mechanics.circle.Circle` | intersecting, tangent, disjoint, nested, coincident circles |
| `test_config.py` | `src.config` | defaults for a missing or empty file, partial override, typos and bad values rejected, repo `config.yaml` loads, configs are immutable |
| `test_can_handler.py` | `src.communication.can_handler` | frame layout for 1 and 2 motors (B-05), size/index validation, send without connection, **real send over python-can's `virtual` bus** |
| `test_encoding.py` | `src.communication.encoding` | `map_value`, `value_to_hex`, `value_to_hex_2` (ported from the legacy suite) |
| `test_datamatrix.py` | `src.datamatrix.create_c_file` | repo CSV is valid, `data.c` is up to date, 7 kinds of bad rows rejected with their line number |

## Expected failures

`test_forward_inverse_roundtrip_everywhere` is marked `xfail(strict=True)`. It documents
**B-08**: the round trip fails below y ≈ 70 mm. The test runs over the working area
(y ≥ 70 mm) passes. When P-15 fixes the bug, the xfail test will start passing, and `strict=True`
then makes it fail until the marker is removed.

## Gaps

- No GUI tests (would need `pytest-qt`). The GUI was smoke-tested offscreen by hand:
  window, follow mode, and an unreachable target.
- No tests of `CANCommunicationHandler` with `socketcan` (needs the Raspberry Pi).
