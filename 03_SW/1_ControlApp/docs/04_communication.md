# 04 – Communication (CAN)

## Status at a glance

| Layer | State |
|-------|-------|
| Protocol definition | `src/datamatrix/MotorCAN.csv`: defined, has a few errors |
| App-side sender (`src`) | **missing**: `src/communication/com.py` is empty |
| App-side sender (`gui`, legacy) | exists, but sends ID 0 with an angle encoding that does not match the CSV |
| Firmware receiver | **missing**: CAN is initialised but never started, and no RX handling |

So **nothing goes over the bus today.** It must be built end to end.

## Physical / link settings

- Raspberry Pi: MCP2515 → SocketCAN interface `can0`, bitrate **125 kbit/s**.
- STM32: 72 MHz SYSCLK, APB1 36 MHz, prescaler 16, 1+15+2 tq. That also gives **125 kbit/s** ✔.
- Standard 11-bit IDs.

## Message matrix (`MotorCAN.csv`)

IDs below are **decimal**, as in the CSV.

| Message | ID | Dir | Signals (bits @ start bit) | Purpose |
|---------|----|-----|----------------------------|---------|
| `Set_motors` | **10** (0x0A) | App → MCU | Motor_1 32@0, Motor_2 32@32 | Target step of each motor |
| `Set_stepps` | **15** (0x0F) | App → MCU | Motor_1 **65**@0 ⚠ | Set the current step without moving |
| `Req_mcu` | **50** (0x32) | App → MCU | Microsteps 1@0, Cur_steps 1@1, Lengths 1@2, Firmware 1@3 | Ask the MCU to broadcast config |
| `Config_steps` | **100** (0x64) | MCU → App | Microstepping_M1 3@0, _M2 3@3 | A4988 microstepping |
| `Config_cur_step` | **101** (0x65) | MCU → App | Motor_1_cur_step 14@0, Motor_2 14@14 | Current step counters |
| `Config_lengths` | **102** (0x66) | MCU → App | Length_1..5, 12 bits each @0,12,24,36,48 | Arm lengths [mm] |
| `Config_firmware` | **103** (0x67) | MCU → App | Major 8@0, Minor 8@8 | Firmware version |

Not defined in the CSV: byte order (Intel/little-endian vs Motorola), signedness of
`Set_motors`, and how a "step" relates to an angle (steps/rev × microstepping × gear ratio).

### Known discrepancies

1. `Set_stepps.Motor_1` is 65 bits long, which cannot fit in a CAN frame (max 64). The
   value range is 16384, which suggests 14 bits was intended.
2. `Set_motors` value range `4294967296` is 2³², one more than the largest 32-bit value.
3. `Config_cur_step` allows 14 bits (0–16383), while `Set_motors` targets are 32 bits.
4. `01_Doc/TECHNICAL_DOCS.md` gives wrong hex IDs (e.g. `Set_motors` = 0x28, `Req_mcu` = 0x64).
   The correct values are in the table above.
5. The legacy sender (`gui/control/_tools.py`) uses **ID 0**. Its payload is 2 × 4 bytes of
   *degrees* (`value_to_hex_2`: `[int_hi, int_lo, frac4_hi, frac4_lo]`), not steps.

## Legacy implementation (`gui/control`)

- `CANCommunicationHandler`
  - `init_communication()` runs `sudo ip link set can0 up type can bitrate 125000` through
    `os.system`, then opens `can.interface.Bus(channel="can0", bustype="socketcan")`.
    On Windows it raises `NotImplementedError`.
  - `send_data("MotorDataFrame")` raises `ValueError` unless initialised.
  - `end_communication()` shuts the bus down and brings `can0` down.
- `MotorDataFrame.set_data(data, motor)`: **bug B-05**. The slice writes are wrong: setting
  motor 0 and then motor 1 leaves `[m1, m1, m1, m1]`, so motor 0's bytes are lost (verified).
- `Calculations` (`_helpers.py`): `map_value` (identity 0–360 → 0–360), `value_to_hex`
  (old sign+int+frac format), and `value_to_hex_2` (current format).
- `MainWindow.update_gui` converts motor 2 with `/3.14*360` instead of `/π*180` (bug B-06).

## Generator `create_c_file.py`

It reads the CSV and writes `data.c` (a `struct Config` and a `config_table[]`). Problems:
it runs at **import** time (no `if __name__ == "__main__"`), it uses paths relative to
the current working directory, and it silently skips rows that don't have exactly 10 columns.
