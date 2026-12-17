# 04 – Communication (CAN, UART, RTT)

## Status at a glance

| Layer | State |
|-------|-------|
| Protocol definition | `src/datamatrix/MotorCAN.csv`: validated by the generator. `Value Range` = **maximum value** (Q5). Byte order: Intel (firmware assumption, see below). |
| Links | Picked in the **Connection** card: **CAN**, **UART** or **RTT (ST-Link)**; start value `config.yaml → connection.link`. Each sends both motor angles at most every 20 ms (newest wins). |
| App → CAN | `CanMotorLink` → `src/communication/can_handler.py`. Still the **interim** format: ID 0 and degrees (P-05). |
| App → UART / RTT | `SerialMotorLink` / `RttMotorLink` (`src/gui/motor_link.py`): the CSV `Set_motors` (ID 10) with **absolute steps** (`MotorUnits`), wrapped in a [stream frame](#uart-and-rtt-links-bypassing-can) (P-19). |
| Firmware | `robot_comm` handles the CSV messages for all links: `can_comm` (CAN RX/TX), `StreamComm` over `Uart2` and `Rtt`. Receives `Set_motors`, `Set_stepps`, `Req_mcu` and answers with `Config_*`. `Set_motors` drives both motors (P-13, see [Firmware motion](#firmware-motion)). Ignores the interim ID 0. |

So over **UART or RTT** the app and the firmware already speak the same protocol; over CAN the app
still sends the interim format. Next: P-05 (CAN on the CSV protocol, RX of `Config_*` replies).

## Physical / link settings

- Raspberry Pi: MCP2515 → SocketCAN interface `can0`, bitrate **125 kbit/s**.
- STM32: 72 MHz SYSCLK, APB1 36 MHz, prescaler 16, 1+15+2 tq. That also gives **125 kbit/s** ✔.
- Standard 11-bit IDs.
- App settings: `config.yaml → can` (`interface`, `channel`, `bitrate`, `relative`).

## UART and RTT links (bypassing CAN)

Both carry the **same messages and payloads** as CAN. A byte stream has no frames of its own,
so each message gets a small wrapper (`src/communication/stream_protocol.py` ↔ firmware
`Core/Src/stream_frame.cpp`):

| Byte | Content |
|------|---------|
| 0 | `0xA5` start of frame |
| 1–2 | CAN ID, little-endian (10 = `Set_motors`) |
| 3 | DLC, 0–8 |
| 4… | payload, exactly the CAN payload |
| last | CRC-8 (poly 0x07, init 0) over bytes 1 … 3+DLC |

Example, `Set_motors` 1000 / −200 steps: `A5 0A 00 08 E8 03 00 00 38 FF FF FF E2`. The parser
skips bytes until a start byte and drops frames with a bad length or CRC.

| Link | Hardware | App setting | How to start |
|------|----------|-------------|--------------|
| **UART** | USART2 of the Blue Pill: **A2 = TX, A3 = RX**, 115200 8N1. A 3.3 V USB-UART adapter (CP2102/CH340/FTDI): adapter RX ← A2, adapter TX → A3, GND–GND. Not wired on the PCB: solder or clip to the Blue Pill pins. | `serial.port` (`COM3`, `/dev/ttyUSB0`), `serial.baudrate` | pick **UART**, Connect |
| **RTT** | The ST-Link on the 4-pin SWD header, no extra wires. OpenOCD reads/writes the firmware's RTT buffers in RAM while it runs. | `rtt.host`, `rtt.port` (9090) | in `2_Firmware`: `openocd -f openocd.cfg -f rtt_server.cfg`, then pick **RTT**, Connect |

Notes:
- Only one program can use the ST-Link: stop any debug session before starting the RTT server.
- The board's `J6 TX/RX` header is **not** a UART: it carries the CAN controller pins PA12/PA11.
  USART1 (PA9/PA10) is not usable either, because PA10 drives `ENABLE_STEPPERS`.
- The app only sends for now; reading the `Config_*` replies is part of P-05.

## Firmware motion

- `Set_motors` targets are **absolute microsteps**, 0 = arm along +X, 9600 per arm turn
  (200 × 16 × gear ratio 3). `A4988::moveTo()` steps there at a constant **2000 steps/s**
  (75 °/s at the arm), set by `STEP_INTERVAL_TICKS` in `main.cpp`; a new target replaces the old one.
- **Shortest way across 0:** the app sends angles wrapped to one turn (0 … 9599). The firmware
  (`motion::nearestTarget`, `Core/Src/motion_wrap.cpp`) moves to the equivalent target nearest to
  where the motor is heading, so at step 5 a request for 9595 (= −5) moves −10 steps, not +9590. The
  step counters go below 0 and past a full turn; `Config_cur_step` reports them wrapped to 0 … 9599.
  `STEPS_PER_ARM_TURN` in `main.cpp` (200 × 16 × 3) must match `config.yaml → motor`.
  Tests: `03_SW/2_Firmware/test` (Unity, `cmake -S . -B build -G "MinGW Makefiles"`).
- **No homing:** the first `Set_motors` after an MCU reset only *sets* the step counters. Put the
  arms in the pose the app shows, then press Connect (the app sends that pose at once).
- A motor turning the wrong way: flip `MOTOR_LEFT_INVERT` / `MOTOR_RIGHT_INVERT` in `main.cpp`.
- No acceleration ramp yet: if the motors stall, raise `STEP_INTERVAL_TICKS`.

### Debugging a link

- **Connection card, robot line:** on Connect the app asks for everything (`Req_mcu` all flags),
  then for the step counters with every keep-alive, and shows the answers: *Robot answers · sent N ·
  received M* plus firmware version, microstepping and step counters. Red *No answer from the robot
  yet* means frames go out but nothing comes back; red *Robot silent for N s* means it stopped.
- **RTT starts OpenOCD by itself** (`rtt.start_server: true`): when nothing listens on `rtt.port`,
  Connect runs `openocd -f openocd.cfg -f rtt_server.cfg` in `rtt.firmware_dir` and stops it on
  Disconnect. OpenOCD is found via `rtt.openocd`, then PATH, then the xPack install. Its output is in
  `logs/openocd.log`; if it fails, its `Error` lines appear in the Connection card. While the app
  holds the ST-Link, VS Code can't flash: disconnect first.
- **`logs/log.log`** now also records Connect / Disconnect, the robot's firmware version and the
  OpenOCD start (INFO). The test suite logs into a temporary folder instead.

### Status LED (PC13)

| Pattern (repeats every second) | Meaning |
|---|---|
| slow blink (0.5 s on, 0.5 s off) | firmware runs, no PC link |
| **double flash** | **UART** link: a valid frame arrived within the last 1.5 s |
| triple flash | RTT link (ST-Link) |

While connected over UART/RTT the app sends a keep-alive every 0.5 s (`Req_mcu` asking for
`Config_cur_step`), so the pattern also holds while the pen rests. Frames with a bad CRC don't count, so a wrong baud rate or swapped TX/RX keeps the slow blink.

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
