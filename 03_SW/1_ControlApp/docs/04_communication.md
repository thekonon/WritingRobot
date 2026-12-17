# 04 – Communication (CAN)

## Status at a glance

| Layer | State |
|-------|-------|
| Protocol definition | `src/datamatrix/MotorCAN.csv`: validated by the generator. `Value Range` = **maximum value** (Q5). Byte order and signedness still undefined. |
| App-side sender | GUI **Connect** → `CanMotorLink` (`src/gui/motor_link.py`) → `src/communication/can_handler.py`. Sends both motor angles at most every 20 ms (newest wins). The format is **interim**: ID 0 and degrees, not the CSV protocol. |
| Firmware receiver | **CAN layer ready** (`2_Firmware/Core/Src/can_comm.cpp`, `can_protocol.cpp`): receives `Set_motors`, `Set_stepps`, `Req_mcu` and answers with `Config_*`. Targets don't move the motors yet (rest of P-13). Ignores the interim ID 0. |

So the GUI already streams angles, but the robot can't understand them yet: the firmware speaks
the CSV protocol, the app still sends the interim format. Next: P-05 (CSV protocol, steps) and the
rest of P-13 (targets → stepping).

## Physical / link settings

- Raspberry Pi: MCP2515 → SocketCAN interface `can0`, bitrate **125 kbit/s**.
- STM32: 72 MHz SYSCLK, APB1 36 MHz, prescaler 16, 1+15+2 tq. That also gives **125 kbit/s** ✔.
- Standard 11-bit IDs.
- App settings: `config.yaml → can` (`interface`, `channel`, `bitrate`, `relative`).

## Message matrix (`MotorCAN.csv`)

IDs below are **decimal**, as in the CSV.

| Message | ID | Dir | Signals (bits @ start bit) | Purpose |
|---------|----|-----|----------------------------|---------|
| `Set_motors` | **10** (0x0A) | App → MCU | Motor_1 32@0, Motor_2 32@32 | Target step of each motor, **absolute** by default (`can.relative: false`) |
| `Set_stepps` | **15** (0x0F) | App → MCU | Motor_1 14@0 | Set the current step without moving |
| `Req_mcu` | **50** (0x32) | App → MCU | Microsteps 1@0, Cur_steps 1@1, Lengths 1@2, Firmware 1@3 | Ask the MCU to broadcast config |
| `Config_steps` | **100** (0x64) | MCU → App | Microstepping_M1 3@0, _M2 3@3 | A4988 microstepping as **log2 of the divisor**: 0 = full, 1 = ½, 2 = ¼, 3 = ⅛, 4 = 1/16 (max 4, initial 4) |
| `Config_cur_step` | **101** (0x65) | MCU → App | Motor_1_cur_step 14@0, Motor_2 14@14 | Current step counters |
| `Config_lengths` | **102** (0x66) | MCU → App | Length_1..5, 12 bits each @0,12,24,36,48 | Arm lengths [mm] |
| `Config_firmware` | **103** (0x67) | MCU → App | Major 8@0, Minor 8@8 | Firmware version |

Not defined in the CSV: byte order (Intel/little-endian vs Motorola) and the signedness of
`Set_motors`. The step ↔ angle relation is given by `config.yaml → motor`.

**Firmware assumption (must match P-05):** Intel / little-endian. Start bit *n* is bit *n* % 8 of
byte *n* / 8, so `int.from_bytes(data, "little") >> start` reads a signal. `Set_motors` is decoded
as unsigned 32-bit, as the CSV range says. MCU → App values above the CSV maximum are clamped.

### Validation (generator)

`create_c_file.py` rejects a row, naming its file and line number, when:
- it doesn't have exactly 10 columns, or a number doesn't parse
- the length is outside 1..64, or start bit + length > 64
- the value range (the **maximum value**) is above 2^length − 1, or the initial value is outside 0..max
- the ID is not a standard 11-bit ID (> 0x7FF)

### Known discrepancies

1. ~~`Set_stepps` 65 bits~~ → fixed to 14 bits (P-07).
2. ~~`Set_motors` range 2³²~~ → 2³²−1, and **all rows now use max-value semantics** (Q5):
   16384 → 16383, 4096 → 4095, 2 → 1. Microstepping is now encoded as log2 (max 4, initial 4);
   the old 3-bit field with initial value 8 couldn't hold its own default.
3. `Config_cur_step` allows 14 bits (0–16383), while `Set_motors` targets are 32 bits.
4. `01_Doc/TECHNICAL_DOCS.md` gives wrong hex IDs (e.g. `Set_motors` = 0x28, `Req_mcu` = 0x64).
   The correct values are in the table above (P-14).
5. The interim sender uses **ID 0** with 2 × 4 bytes of *degrees*, not steps on ID 10.

## Interim implementation (`src/communication`)

Ported from the legacy `gui/control` in P-01, with B-05 fixed. P-05 replaces it.

- `CANCommunicationHandler(config: CanConfig)`
  - `init_communication()`: for `socketcan`, runs
    `sudo ip link set <channel> up type can bitrate <bitrate>` (Linux only, `NotImplementedError`
    on Windows), then opens `can.interface.Bus`. With `interface: virtual` it works on any OS.
  - `send_data("MotorDataFrame")` raises `ValueError` unless connected.
  - `end_communication()` shuts the bus down (and brings the socketcan link down).
  - `is_connected` property.
- `MotorDataFrame(total_motors=1|2, msg_id=0)`: 4 bytes per motor. Motor 0 → bytes 0–3,
  motor 1 → bytes 4–7. Wrong sizes and indices raise `ValueError`.
- `Calculations` (`encoding.py`):
  - `value_to_hex_2(deg)`: wraps the value to [0, 360) and returns
    `[int_hi, int_lo, frac4_hi, frac4_lo]`. This is the current format.
  - `value_to_hex(deg)`: the old sign+int+2-digit format.
  - `map_value`/`map_to_data`: identity mapping 0–360 → 0–360, then `value_to_hex_2`.

## Generator `create_c_file.py`

```powershell
python src/datamatrix/create_c_file.py     # works from any working directory
```

It reads `MotorCAN.csv` (next to the script) and writes `data.c`: `#include <stdint.h>`, a
`struct Config` and a `config_table[]`. Struct fields changed in P-07:
- `id` is `uint16_t`, so it can hold all 11-bit IDs.
- `max_value` and `value` are `uint32_t`, so they can hold 2³²−1.
- `source` is `char[11]`. `"Controller"` plus its terminator didn't fit in the old `char[10]`.

`test_datamatrix.py` fails if `data.c` is out of date.
