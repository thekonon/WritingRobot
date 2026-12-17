# 0_Settings

All settings of the Writing Robot in one place, shared by the ControlApp and the firmware.

| File | What |
|---|---|
| `settings.yaml` | **The settings.** Edit this one. |
| `generate.py` | Writes `settings.h` from `settings.yaml`. |
| `settings.h` | Generated constants for the firmware (`namespace settings`). Don't edit it. |

## Who reads what

- **ControlApp** (`1_ControlApp/src/config.py`) loads `settings.yaml` at start: window, robot
  geometry, motor, motion, links. Unknown keys are rejected; a missing key falls back to the default
  in `config.py`. Another file can be given with `python main.py --config other.yaml`.
- **Firmware** (`2_Firmware`) includes `settings.h`. It holds the robot lengths, the motor
  (steps per arm turn, microstepping, direction inversion), the motion limits and queue size, and the
  UART baud rate. Its include path is set in `STM32-for-VSCode.config.yaml` and in the CubeIDE
  project (`.cproject`).

## After a change

```
python 0_Settings/generate.py          # regenerate settings.h (the ControlApp's .venv has PyYAML)
python 0_Settings/generate.py --check  # only check; exit 1 if settings.h is stale
```

Then rebuild and flash the firmware. A ControlApp test (`test_settings_header`) fails while
`settings.h` is out of date, so the two can't drift apart unnoticed.

## Motion limits (`motion:`)

The firmware plans in **microsteps per motor**. Both motors have the same limits.

| Key | Unit | Meaning |
|---|---|---|
| `max_velocity` | steps/s | Top speed of a motor. |
| `acceleration` | steps/s² | Constant acceleration and deceleration of a motor. |
| `max_speed_jump` | steps/s | How much a motor's speed may change at once where two moves meet (a corner). Larger = faster through corners, harder on the motors. |
| `queue_size` | moves | How many `Set_motors` the firmware buffers to look ahead. Power of 2. |

With 12000 steps per arm turn, 3000 steps/s = 90 °/s at the arm.
