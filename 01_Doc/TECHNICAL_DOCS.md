# TECHNICAL DOCUMENTATION - WritingRobot

**Generated from code analysis on 2026-12-17**  
*Complete technical specifications for the WritingRobot project*

---

## 1. PROJECT OVERVIEW

**WritingRobot** is a physical drawing robot that can create arbitrary drawings through computer control. The system consists of:

### Hardware Architecture
```
┌─────────────────────────────────────────────────────────────┐
│                    RASPBERRY PI 4 (Main Control)          │
│                        ┌───────────┐                       │
│                         │  MCP2515 │   CAN Bus            │
│                         │    CAN    │ → Serial Communication│
│                         └───────┬───┘                       │
│                                 │                            │
│                      ┌──────────┴──────────┐                │
│                      │                     │                │
│             ┌────────▼──────┐  ┌──────────▼──────┐          │
│             │   STM32       │  │  MCP2515       │          │
│             │   Bluepill    │  │   (Slave)       │          │
│             │ STM32F103C6T6 │  │                  │          │
│             └───────┬───────┘  └──────────────────┘         │
│                     │                                         │
│             ┌───────▼─────────┐                              │
│             │  A4988 Driver   │ x2                           │
│             │  Motor Control  │                              │
│             │                  │                              │
│             │    MOTOR 1      │                              │
│             └──────────────────┘                              │
│                     │                                         │
│             ┌───────▼─────────┐                              │
│             │   STEPPER M1   │                              │
│             │                  │                              │
│             └──────────────────┘                              │
│                      │                                       │
│             ┌─────────▼────────┐                             │
│             │    MOTOR 2      │                             │
│             └──────────────────┘                             │
│                     │                                        │
│             ┌───────▼─────────┐                             │
│             │   STEPPER M2   │                             │
│             └──────────────────┘                             │
└─────────────────────────────────────────────────────────────┘
```

### Key Specifications

| Component | Specification | Purpose |
|-----------|---------------|---------|
| **Raspberry Pi 4** | ARMv8, Quad-core 1.5GHz | Main controller, GUI, Python application |
| **MCP2515 CAN** | 1 Mbit/s SPI interface | Serial-to-CAN bridge for STM32 communication |
| **STM32F103C6T6** | Cortex-M3, 72MHz | Motor control unit |
| **A4988 Drivers** | Full-step/microstepping support | Stepper motor control |
| **Power Supply** | L7805 (5V/1A) + external 12V → 5V conversion | Power for MCU, drivers |

---

## 2. CAN COMMUNICATION PROTOCOL (`MotorCAN.csv`)

### Protocol Overview
- **Master/Slave Architecture**: Raspberry Pi (Master) → STM32 (Slave)
- **CAN Bus Speed**: Not specified in code (default MCP2515 settings)
- **Protocol Type**: Application Layer Protocol over CAN

### Message Dictionary

| Signal Group | ID (Dec) | Signals | Description | Source |
|--------------|----------|---------|-------------|--------|
| **Req_mcu** | 0x64 | Microsteps (50), Cur_steps (50), Lengths (50), Firmware (50) | Request MCU to broadcast configuration/step data | Controller |
| **Set_motors** | 0x28 | Motor_1 (10), Motor_2 (10) | Set microstep position for both motors | Controller |
| **Set_stepps** | 0x3F | Motor_1 (15) | Set absolute step without moving | Controller |

| Signal Group | ID | Name | Unit | Length | Bits | Start Bit | Value Range | Initial Value | Source | Description |
|--------------|----|------|------|--------|------|-----------|-------------|---------------|--------|-------------|
| Config_steps | 0x64 | Microsteps_M1 | - | 3 | 0 | 8-8 | 8-8 | MCU | A4988 microstepping for Motor 1 |
| Config_steps | 0x64 | Microsteps_M2 | - | 3 | 3 | 8-8 | 8-8 | MCU | A4988 microstepping for Motor 2 |
| Config_cur_step | 0x67 | Cur_step_M1 | - | 14 | 0 | 0-14 | 0-16384 | MCU | Current microstep count Motor 1 |
| Config_cur_step | 0x67 | Cur_step_M2 | - | 14 | 14 | 0-14 | 0-16384 | MCU | Current microstep count Motor 2 |
| Config_lengths | 0x66 | Length_1 | mm | 12 | 0 | 0-12 | 0-4096 | MCU | Arm length l1 in millimeters |
| Config_lengths | 0x66 | Length_2 | mm | 12 | 12 | 0-12 | 0-4096 | MCU | Arm length l2 in millimeters |
| Config_lengths | 0x66 | Length_3 | mm | 12 | 24 | 0-12 | 0-4096 | MCU | Arm length l3 in millimeters |
| Config_lengths | 0x66 | Length_4 | mm | 12 | 36 | 0-12 | 0-4096 | MCU | Arm length l4 in millimeters |
| Config_lengths | 0x66 | Length_5 | mm | 12 | 48 | 0-12 | 0-4096 | MCU | Arm length l5 in millimeters |
| Config_firmware | 0x65 | Major | - | 8 | 0 | 0-8 | 0-255 | MCU | Firmware major version number |
| Config_firmware | 0x65 | Minor | - | 8 | 8 | 0-8 | 0-255 | MCU | Firmware minor version number |

### CAN Frame Structure (Byte Order)
```python
# Example: Req_mcu.Microsteps_M1 = 2, Req_mcu.Cur_steps = 100
# CAN Frame ID: 0x64 (Request step configuration)
# Data: [req_flag] [Microsteps_M1] [Cur_steps_M1] [Cur_steps_M2]

# Example: Set_motors.Motor_1 = 50, Set_motors.Motor_2 = 75
# CAN Frame ID: 0x28 (Set motor position)
# Data: [Motor_1_low] [Motor_1_high] [Motor_2_low] [Motor_2_high]
```

### Data Types in CAN Bus
- **Floats**: Stored as 32-bit IEEE754 in little-endian format
- **Integers**: 8-bit to 16-bit signed values, little-endian
- **Length Signals**: Little-endian, byte order: [LSB0] [LSB1] ... [MSB]

---

## 3. ROBOT KINEMATICS CONSTANTS (`constants.py`)

### Robot Dimensions

| Parameter | Value (mm) | Description |
|-----------|------------|-------------|
| **l1** | 100.0 | Link 1 length - End effector to joint 2 |
| **l2** | 100.0 | Link 2 length - Joint 2 to joint 3 |
| **l3** | 100.0 | Link 3 length - Joint 3 to joint 4 |
| **l4** | 100.0 | Link 4 length - Joint 4 to fixed point |
| **l5** | 50.0 | Link 5 length - Distance from fixed point to base |

### Robot Configuration

| Parameter | Value | Description |
|-----------|-------|-------------|
| **INIT_END_POINT** | (25, 150) | Initial end effector position in mm |
| **APP_WIDTH** | 900 | GUI window width in pixels |
| **APP_HEIGHT** | 800 | GUI window height in pixels |

### Kinematics Notes
- The robot uses a **5-link planar arm** mechanism
- Inverse kinematics calculates motor angles from end-effector position
- Motor angles are normalized to [0, 2π) range with ±0.05 tolerance ignored
- Current configuration produces circular trajectory capability

---

## 4. STM32F103C6T6 PIN DEFINITIONS (`main.h`)

### GPIO Pin Map (STM32 Bluepill - Board Header)

| Signal | Port | Pin # | Function | Description |
|--------|------|-------|----------|-------------|
| **LED** | C | 13 | Output | Status LED for MCU activity |
| **DIR_2** | A | 6 | Output | Direction control Motor 2 |
| **STEP_2** | A | 7 | High-speed Output | Step pulses Motor 2 |
| **DIR_1** | B | 0 | Output | Direction control Motor 1 |
| **STEP_1** | B | 1 | High-speed Output | Step pulses Motor 1 |
| **ENABLE_STEPPERS** | A | 10 | Output | Enables all stepper drivers |
| **SLEEP_STEPPERS** | B | 7 | Output | Puts steppers in sleep mode |
| **RESET_STEPPERS** | B | 6 | Output | Resets motor microsteps to zero |
| **MS3** | B | 3 | Output | Motor 3 reset line (N/A - unused) |
| **MS2** | B | 4 | Output | Motor 2 reset line (N/A - unused) |
| **MS1** | B | 5 | Output | Motor 1 reset line (N/A - unused) |

### Timer Configuration (`main.cpp`)

| Timer | Function | Prescaler | Period | Interrupt |
|-------|----------|-----------|--------|-----------|
| **TIM2** | Microstep control (stepper motor pulsing) | 71 | 99 | 100 µs (timer tick) |
| **TIM1** | High-resolution timing, PWM generation | 719 | 65535 | - |
| **TIM3** | Additional timers, not yet configured | 71 | 65535 | - |

### Timer Settings
- **Base Clock**: 1 MHz (from STM32 clock configuration)
- **TIM2 Frequency**: 14.08 kHz (prescaler 71, period 99 → 69.8 µs ticks)
- **Motor Control**: Toggle pulses every 100 µs (actual timing in `update_timer_period_us()`)

---

## 5. T-CURVE LIBRARY API (`tcurve.h`)

### Class: `TCurve` - Motion Profile Generator

**Purpose**: Generates smooth acceleration/velocity profiles for motion control

### Constructor & Destructor
```cpp
TCurve();              // Create with default settings (0 accel, 0 velocity)
~TCurve();             // Clean up internal state
```

### Configuration Methods

| Method | Parameter | Description |
|--------|-----------|-------------|
| `setAcceleration(float)` | max_acceleration | Maximum acceleration in mm/µs² |
| `setMaxVelocity(float)` | max_velocity | Maximum velocity in mm/µs |
| `setDeltaPhi(float)` | delta_phi | Angular change per step (microsteps) |

### Query Methods

| Method | Return Type | Description |
|--------|-------------|-------------|
| `getAcceleration()` | float | Current maximum acceleration |
| `getMaxVelocity()` | float | Current maximum velocity |
| `getDeltaPhi()` | float | Delta angle per microstep |
| `getT1()` | float | Initial time constant for curve |
| `getT2()` | float | Final time constant for curve |
| `getTMax()` | float | Maximum time duration in µs |
| `getWMax()` | float | Maximum angular velocity |

### Internal Methods

| Method | Description |
|--------|-------------|
| `recalculateInternalVariables()` | Update T_curve parameters based on settings |
| `resetInternalVariables()` | Reset curve state to initial configuration |
| `getPoint(float t, float* x)` | Get point on trajectory at time t (microseconds) |

### Error Codes

| Error Code | Value | Description |
|------------|-------|-------------|
| **OK** | 0 | Success |
| **NotOk** | 1 | General error |
| **InvalidSetting** | 2 | Invalid parameter value |
| **MustBeNonZeroFinite** | 3 | Parameter must be > 0 and finite |
| **TimeOutOfRange** | 4 | Time value out of valid range |
| **NotImplemented** | 5 | Feature not yet implemented |
| **NotInitialized** | 6 | Object not properly initialized |

### Current Configuration (from main.cpp)

```cpp
curve.setAcceleration(50.0f);      // 50 mm/µs² max accel
curve.setMaxVelocity(25.0f);        // 25 mm/µs max velocity
curve.setDeltaPhi(10.0f);           // 10 microsteps per step
```

---

## 6. SOFTWARE ARCHITECTURE (`1_ControlApp`)

### Directory Structure
```
1_ControlApp/
├── main.py                          # Application entry point (Qt)
├── requirements.txt                 # Python dependencies
├── src/
│   ├── __init__.py
│   ├── constants.py                # Robot dimensions, app settings
│   ├── logger.py                    # Logging configuration wrapper
│   │
│   ├── communication/
│   │   ├── com.py                  # CAN bus interface (TODO: implement)
│   │   └── __init__.py
│   │
│   ├── datamatrix/
│   │   ├── create_c_file.py        # Code generator for C files
│   │   ├── data.c                   # CAN protocol implementation (TODO)
│   │   ├── MotorCAN.csv            # Protocol specification
│   │   └── __init__.py
│   │
│   ├── gui/                        # Qt GUI components
│   │   ├── constants.py
│   │   ├── graphics.py             # Drawing primitives
│   │   ├── main_window.py          # Main window controller
│   │   ├── motor_dial.py           # Motor angle display widget
│   │   ├── temp.py                  # Temporary settings storage
│   │   ├── _logger_settings.py     # Console/file logging
│   │   ├── __init__.py
│   │   ├── control_panel.py        # Control widgets factory
│   │   ├── drawing_widget.py       # Canvas/drawing interface
│   │   └── gui.py                  # Main GUI class (RobotGUI)
│   │
│   ├── mechanics/                   # Robot kinematics & physics
│   │   ├── circle.py               # Circle geometry helper
│   │   ├── mixins.py               # Calculation mixin classes
│   │   ├── robot.py                # Main Robot class with kinematics
│   │   ├── __init__.py
│   │   └── settings.yaml           # Physical robot parameters
│   │
│   └── test/                        # Unit tests
│       ├── test_calculations.py    # Kinematics tests
│       ├── test_circle.py          # Geometry tests
│       ├── test_helpers.py         # Utility functions
│       ├── test_robot.py           # Robot class integration tests
│       └── __pycache__/
├── gui/                            # GUI modules (separate from src/gui)
└── .pytest_cache/
```

### Software Stack (from requirements.txt)

| Library | Version | Purpose |
|---------|---------|---------|
| **PySide6** | 6.7.0 | Qt application framework (GUI, Canvas) |
| **Python-CAN** | 4.3.1 | CAN bus communication library |
| **matplotlib** | 3.8.4 | Plotting/drawing visualization |
| **numpy** | 1.26.4 | Numerical computations |
| **scipy** | 1.13.1 | Scientific computing, curve fitting |
| **PyYAML** | 6.0.1 | YAML configuration parsing |
| **pytest** | 8.1.1 | Unit testing framework |
| **contourpy** | 1.2.1 | Vector path drawing (Qt) |
| **cycler** | 0.12.1 | Matplotlib styling |

### Software Components Explained

#### `src/mechanics/robot.py` - Main Robot Class
- **Purpose**: Handles robot kinematics and motion planning
- **Key Methods**:
  ```python
  set_motor_angles(angle_1, angle_2)  # Calculate endpoint from angles
  get_motor_angles()                   # Get angles for current position
  set_end_point(end_point)             # Set target position (inverse kinematics)
  get_end_point()                      # Get calculated end point
  get_points()                         # Get all link positions
  ```
- **Kinematics Algorithm**: Uses law of cosines to calculate motor angles
- **Tolerance**: ±0.05 rad tolerance threshold for zero angle

#### `src/gui/gui.py` - Main GUI (`RobotGUI`)
- **Purpose**: Qt application main window
- **Layout Structure**:
  ```
  ┌────────────────────────────────┐
  │    Drawing Canvas (900×800)   │
  ├────────────────────────────────┤
  │   [Buttons Panel]      [Knobs] │
  └────────────────────────────────┘
  ```
- **Features**: 
  - Motor angle controls via buttons and rotary dials
  - Visual display of robot configuration
  - Drawing widget for trajectory visualization

#### `src/gui/drawing_widget.py` - Canvas Implementation
- **Purpose**: Displays drawing on canvas, handles user input
- **Integration**: Links with `Robot` class to update positions
- **Controls**: User can control end-effector position via UI

---

## 7. FIRMWARE STRUCTURE (`2_Firmware`)

### Directory Structure
```
2_Firmware/
├── Core/                              # Main firmware application
│   ├── Inc/
│   │   ├── main.h                    # Pin definitions, includes
│   │   ├── stm32f1xx_hal_conf.h     # HAL configuration
│   │   ├── stm32f1xx_it.h           # Interrupt handlers
│   │   └── tcurve.h                  # Motion profile library
│   │
│   └── Src/
│       ├── main.c                    # Application entry point
│       ├── stm32f1xx_hal_msp.cpp    # MSP configuration
│       ├── stm32f1xx_it.cpp          # Interrupt handlers
│       ├── syscalls.c
│       ├── sysmem.c
│       ├── system_stm32f1xx.c        # System clock config
│       └── tcurve.cpp                 # Motion profile implementation
│
├── Debug/                             # Build artifacts
│   ├── WritingRobot.elf               # Compiled binary
│   └── ... (object files, maps, etc)
│
├── Drivers/                           # STM32 HAL library
│   └── STM32F1xx_HAL_Driver/
│
├── CMSIS/                             # ARM Cortex-M libraries
│   └── Device/ST/STM32F1xx
│
├── Unity/                             # Test framework
│   ├── src/unity.c/h                  # Test library
│   ├── tests/                          # Unit tests
│   ├── examples/                       # Example projects
│   └── docs/                           # Documentation
│
└── build/                             # CMake build output
```

### Startup & Configuration Files
- **STM32F103C6TX_FLASH.ld**: Memory layout (flash 1MB, SRAM 768KB)
- **WritingRobot.launch**: STM32CubeIDE launch configuration
- **WritingRobot.ioc**: CubeIDE project file (Intel OpenCL?)

### Build Configuration (`Debug/makefile`)
Based on standard STM32CubeIDE configuration:
- **Compiler**: GCC for ARM Cortex-M3 (ARM GCC)
- **Flash Memory**: 1 MB (STM32F103C6T6 maximum)
- **Sram Size**: 768 KB
- **Clock Speed**: 72 MHz

---

## 8. DOCUMENTATION FILES STRUCTURE (`01_Doc`)

### Img/Board/
| File | Description |
|------|-------------|
| `Board_scheme.png` | Complete wiring schematic (actual PCB) |
| `Board_scheme_silk_on.png` | Silk screen layer view |
| `Board_3d_without_components.png` | 3D assembly (unpopulated board) |
| `Board_3d_with_components.png` | 3D assembly (fully populated) |

### Img/Computation/
| File | Description |
|------|-------------|
| `comp.png` | Basic computation diagram |
| `computation.png` | Full computation flowchart |
| `comp_2.png` | Second computation variant |
| `Comp_new.png` | Optimized computation scheme |
| `Comp_new_2.png` | Alternative optimized scheme |
| `Comp_new_3.png` | Third optimization |
| `new_docu.dft` | Design file (Keypad Designer) |

### Img/Electrical/
| File | Description |
|------|-------------|
| `Arduino.png` | STM32 Bluepill schematic diagram |
| `Arduino_old.png` | Previous design variant |
| `MCP2515.png` | CAN bridge module (STM32) wiring |
| `MCP2551.png` | Alternative CAN interface |
| `L7805.png` | Power supply (voltage regulator) diagram |
| `Power.png` | Overall power distribution |
| `Stepper_1.png` | Motor 1 driver + stepper connection |
| `Stepper_2.png` | Motor 2 driver + stepper connection |

### Img/TCurve/
| File | Description |
|------|-------------|
| `Symetry.png` | Symmetric T-curve profile |
| `Comparison.png` | T-curve vs standard motion comparison |

### Img/Traectory/
| File | Description |
|------|-------------|
| `comp_1.png` | Trajectory comparison |

---

## 9. PCB DESIGN (`02_HW/board`)

### KiCad Files
| File | Size | Description |
|------|------|-------------|
| `WritingRobotV2.kicad_pcb` | 248 KB | Main PCB design (2-layer) |
| `WritingRobotV2.kicad_sch` | 138 KB | Complete schematic |
| `WritingRobotV2-F_Cu.gtl` | 9.7 KB | Copper layer (Top/Bottom) |
| `WritingRobotV2-F_Silkscreen.gto` | 12.7 KB | Silk screen layer |
| `WritingRobotV2-PTH.drl` | 1.5 KB | Through-hole drill map |
| `WritingRobotV2-NPTH.drl` | 281 B | SMD drill map (no pads) |
| `WritingRobotV2-PTH-drl_map.gbr` | 42 KB | Thru-hole drill annotations |
| `WritingRobotV2-NPTH-drl_map.gbr` | 3.9 KB | SMD drill annotations |

### Manufacturability Files (`fab/`)
| File | Size | Description |
|------|------|-------------|
| `WritingRobotV2-B_Cu.gbl` | 11 KB | Bottom copper layer |
| `WritingRobotV2-B_Paste.gbp` | 508 B | Solder paste mask (Bottom) |
| `WritingRobotV2-B_Silkscreen.gbo` | 7.4 KB | Silk screen (Bottom) |
| `WritingRobotV2-F_Cu.gtl` | 9.7 KB | Top copper layer |
| `WritingRobotV2-F_Paste.gtp` | 508 B | Solder paste mask (Top) |
| `WritingRobotV2-F_Silkscreen.gts` | 4.3 KB | Silk screen (Top) |

### CAD Models (`extra_models/`)
| File | Description |
|------|-------------|
| `A4988 STEPPER MOTOR DRIVER CARRIER.step` | A4988 driver PCB model |
| `Arduino Nano.STEP` | Arduino Nano footprint |

### Custom Symbols (`imgs/pikachu.kicad_mod`)
- **Custom symbols** for board markings (Pikachu-themed design)
- Includes schematic, symbols, and workspace files

---

## 10. DEVELOPMENT GUIDELINES

### Python Development (`1_ControlApp`)

#### Installation Steps
```bash
# Install Python 3.12+
# Install dependencies:
pip install -r requirements.txt

# For GUI (Qt):
pyqt5-mkspecs/linux-g++/gcc-6_4 or qtbase6-dev linux-x86_64
# On Windows, use pip to install PySide6

# Test the application:
python main.py
```

#### Running Tests
```bash
# Run all tests
pytest src/1_ControlApp/test/ -v

# Run specific test file
pytest src/1_ControlApp/test/test_robot.py -v

# Debug mode
pytest --debug
```

### Firmware Development (`2_Firmware`)

#### STM32CubeIDE Project Configuration
- **Platform**: STM32F103C8 (Bluepill equivalent)
- **Memory**: Flash 1 MB, RAM 768 KB
- **Clock**: 72 MHz HSE
- **Debug**: ST-Link/V2

#### Build Commands
```bash
# From CubeIDE: File → Clean Project, then Rebuild All
# OR manually:
arm-none-eabi-gcc -O3 -Wall -mcpu=cortex-m3 \
    Core/Src/*.c Core/Src/*.cpp \
    Drivers/STM32F1xx_HAL_Driver/Drivers/*/Src/stm32f1xx_hal*.c \
    CMSIS/Device/ST/STM32F1xx/Source/TSI/ARMCM3_Lib/src/core_cm3.c \
    -o WritingRobot.elf

# Link:
arm-none-eabi-gcc -nostartfiles -T startup_stm32f103c6tx.s \
    -lmeminfo.ld WritingRobot.elf -o WritingRobot.bin
```

#### Upload Firmware
- **Tool**: STM32CubeProgrammer or ST-LINK Utility
- **Port**: COMx (Windows) / USB serial device
- **Speed**: 1 Mbit/s recommended

---

## 11. TROUBLESHOOTING GUIDE

### Common Issues

| Symptom | Possible Cause | Solution |
|---------|---------------|----------|
| Motor not responding | Enable/steppers pins wrong | Check main.h pin numbers (A6, A7, B0-B5) |
| CAN communication fails | MCP2515 SPI config | Verify baud rate matches Pi and MCU |
| GUI shows black window | Qt dependencies missing | Install PySide6 + Qt base modules |
| Motor moves slowly | Microstep value incorrect | Verify `Config_steps` ID (0x64), start bit 8 |
| Firmware not flashing | STM32 reset pin stuck | Check RESET_STEPPERS on B6, ensure set state |

### CAN Debugging Checklist
1. Verify MCP2515 SPI enabled and configured
2. Confirm CAN frames received by Pi (`python-can` logs)
3. Check MCU CAN TX via Serial (use `mcp250x` library in Python)
4. Inspect `MotorCAN.csv` for correct ID/signals

---

## 12. TODO & MISSING IMPLEMENTATIONS

### High Priority
- [ ] Implement `src/communication/com.py` - CAN protocol layer
- [ ] Add CAN frame transmission to Pi from GUI commands
- [ ] Verify STM32 CAN TX pin configuration in firmware
- [ ] Document power consumption and safe operating limits
- [ ] Add calibration routine for microstepping alignment

### Medium Priority
- [ ] Implement trajectory generation from drawing points
- [ ] Add collision detection algorithm
- [ ] Create GUI drawing from point array
- [ ] Add firmware unit tests (Unity tests exist but not run)
- [ ] Generate `create_c_file.py` implementation for CAN protocol

### Testing Coverage
```python
# Test files created:
src/test/test_calculations.py     # Robot kinematics math
src/test/test_circle.py           # Geometry functions
src/test/test_helpers.py          # Utility functions
src/test/test_robot.py            # Integration tests
```

---

## 13. REFERENCES & CITATIONS

- **STM32F103C6T6 Datasheet**: STMicroelectronics (2025)
- **MCP2515 CAN Interface Manual**: Microchip/Infineon
- **A4988 Stepper Driver Datasheet**: Pololu/Adafruit
- **Raspberry Pi 4 Documentation**: Raspberry Pi Foundation

---

*Generated automatically from code analysis on 2026-12-17*  
*For development and documentation purposes only*
