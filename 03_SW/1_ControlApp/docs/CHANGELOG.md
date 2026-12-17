# Changelog

Implemented changes, newest first. Each entry references its proposal from
[07_proposals.md](07_proposals.md).

## 2026-12-17 – Phase 1 + 2 (approved proposals)

- **P-04** `config.yaml` + `src/config.py` (frozen dataclasses, defaults, strict validation).
  Includes the Q1–Q3 answers: `motor.gear_ratio: 3` (placeholder), `can.relative: false`.
  Removed `src/constants.py`.
- **P-02** `Robot.set_end_point` / `set_motor_angles` are atomic (`_solve()` is pure).
  The canvas keeps the last valid pose and shows a red ✖ at an unreachable mouse position. Fixes B-01, B-04.
- **P-03** Removed the 0.05 rad angle snap, normalised with `math.tau`. Fixes B-02 (up to 7.9 mm error), B-03.
- **P-12** `Robot.get_limits()` returns the exact singular boundary for any l2/l4, as polylines.
- **P-09** `self.layout` → `self.main_layout`, `show()` moved to `main.py` (now has `main()`),
  explicit imports, no import-order trap, logs go to `logs/log.log`.
- **P-01** Deleted the legacy `gui/` package. Ported to `src/communication/` (CAN handler with
  B-05 fixed, settings from `CanConfig`; encoders) and `src/gui/motor_dial.py`. Moved
  `Main_scheme.dft` to `docs/mechanics/`. Dropped `test_calculations.py` and the scratch files.
- **P-07** `create_c_file.py`: `__main__` guard, paths relative to the script, row validation
  with line numbers, C struct widened (`uint16_t id`, `uint32_t` values, `char source[11]`).
  CSV: `Set_stepps` 65 → 14 bits, `Set_motors` range 2³² → 2³²−1. Regenerated `data.c`. Fixes B-07.
- **P-08** UTF-8 `requirements.txt` (runtime only), `requirements-dev.txt`, and `pyproject.toml`
  with the pytest config. Removed the `sys.path` hacks from the tests.
- **P-10** New tests: config, CAN handler (virtual bus), datamatrix, and robot state safety,
  tip closure, FK↔IK round trip, and workspace curve. **63 passed, 2 xfailed.**
- New findings: **B-08** (FK picks the wrong branch near the motors) → **P-15**, and
  **Q5** (meaning of the CSV `Value Range` column).

## 2026-12-17 – Docs

- Docs created (`docs/`), describing the state of branch `ControlAppRework`. No code changes.
