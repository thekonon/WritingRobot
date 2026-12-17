"""Application configuration: defaults in code, overridable by 03_SW/0_Settings/settings.yaml.

settings.yaml is shared with the firmware (0_Settings/generate.py turns it into settings.h).
"""

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH: Path = Path(__file__).resolve().parents[2] / "0_Settings" / "settings.yaml"


@dataclass(frozen=True)
class AppConfig:
    title: str = "Writing Robot"
    width: int = 1280
    height: int = 820
    theme: str = "dark"  # first start only; afterwards the last choice is remembered

    def __post_init__(self) -> None:
        if self.theme not in ("dark", "light"):
            raise ValueError(f"app.theme must be 'dark' or 'light', got {self.theme!r}")


@dataclass(frozen=True)
class RobotConfig:
    """Geometry of the five-bar linkage, see docs/03_kinematics.md."""

    lengths: tuple[float, float, float, float, float] = (100.0, 100.0, 100.0, 100.0, 50.0)
    initial_position: tuple[float, float] = (25.0, 150.0)

    def __post_init__(self) -> None:
        lengths = tuple(float(v) for v in self.lengths)
        position = tuple(float(v) for v in self.initial_position)
        if len(lengths) != 5:
            raise ValueError(f"robot.lengths needs 5 values (l1..l5), got {len(lengths)}")
        if any(v <= 0 for v in lengths):
            raise ValueError(f"robot.lengths must all be positive, got {lengths}")
        if len(position) != 2:
            raise ValueError(f"robot.initial_position needs 2 values, got {len(position)}")
        # frozen dataclass: normalise through object.__setattr__
        object.__setattr__(self, "lengths", lengths)
        object.__setattr__(self, "initial_position", position)


@dataclass(frozen=True)
class MotorConfig:
    steps_per_rev: int = 200
    microstepping: int = 16
    gear_ratio: float = 3.75
    invert: tuple[bool, bool] = (False, False)  # left, right: used by the firmware

    def __post_init__(self) -> None:
        invert = tuple(self.invert)
        if len(invert) != 2 or not all(isinstance(v, bool) for v in invert):
            raise ValueError(f"motor.invert needs 2 booleans (left, right), got {self.invert!r}")
        object.__setattr__(self, "invert", invert)


@dataclass(frozen=True)
class MotionConfig:
    """Limits of the firmware's motion planner, per motor, in microsteps (docs/04_communication.md)."""

    max_velocity: float = 3000.0  # [steps/s]
    acceleration: float = 20000.0  # [steps/s²]
    max_speed_jump: float = 200.0  # [steps/s] instant speed change at a corner
    queue_size: int = 32  # Set_motors the firmware buffers (power of 2)

    def __post_init__(self) -> None:
        for name in ("max_velocity", "acceleration", "max_speed_jump"):
            if float(getattr(self, name)) <= 0:
                raise ValueError(f"motion.{name} must be positive, got {getattr(self, name)!r}")
        if not 2 <= self.queue_size <= 128 or self.queue_size & (self.queue_size - 1):
            raise ValueError(f"motion.queue_size must be a power of 2 in 2..128, got {self.queue_size!r}")


@dataclass(frozen=True)
class CanConfig:
    interface: str = "socketcan"
    channel: str = "can0"
    bitrate: int = 125000
    relative: bool = False


LINK_TYPES: tuple[str, ...] = ("can", "serial", "rtt")


@dataclass(frozen=True)
class ConnectionConfig:
    link: str = "can"  # link selected at start: can | serial | rtt

    def __post_init__(self) -> None:
        if self.link not in LINK_TYPES:
            raise ValueError(f"connection.link must be one of {LINK_TYPES}, got {self.link!r}")


@dataclass(frozen=True)
class SerialConfig:
    """UART straight to the STM32 (USART2, PA2/PA3) through a USB-UART adapter."""

    port: str = "COM3"
    baudrate: int = 115200


@dataclass(frozen=True)
class RttConfig:
    """RTT over the ST-Link, served by OpenOCD (rtt_server.cfg in the firmware folder)."""

    host: str = "127.0.0.1"
    port: int = 9090
    start_server: bool = True  # start OpenOCD on Connect if nothing listens on the port
    openocd: str = ""  # path to openocd; "" = PATH, then the xPack install in %APPDATA%
    firmware_dir: str = "../2_Firmware"  # holds openocd.cfg + rtt_server.cfg; relative to settings.yaml


@dataclass(frozen=True)
class Config:
    app: AppConfig = field(default_factory=AppConfig)
    robot: RobotConfig = field(default_factory=RobotConfig)
    motor: MotorConfig = field(default_factory=MotorConfig)
    motion: MotionConfig = field(default_factory=MotionConfig)
    connection: ConnectionConfig = field(default_factory=ConnectionConfig)
    can: CanConfig = field(default_factory=CanConfig)
    serial: SerialConfig = field(default_factory=SerialConfig)
    rtt: RttConfig = field(default_factory=RttConfig)


def _build_section(section_cls: type, name: str, values: Any) -> Any:
    if values is None:
        return section_cls()
    if not isinstance(values, dict):
        raise ValueError(f"Config section '{name}' must be a mapping")
    allowed = {f.name for f in fields(section_cls)}
    unknown = set(values) - allowed
    if unknown:
        raise ValueError(f"Unknown key(s) in config section '{name}': {sorted(unknown)}")
    return section_cls(**values)


def load_config(path: Path | str | None = None) -> Config:
    """Load settings.yaml; a missing file or missing keys fall back to the defaults."""
    path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not path.exists():
        return Config()
    with path.open(encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top level must be a mapping")

    sections = {f.name: f for f in fields(Config)}
    unknown = set(data) - set(sections)
    if unknown:
        raise ValueError(f"Unknown config section(s): {sorted(unknown)}")
    section_types = {
        "app": AppConfig,
        "robot": RobotConfig,
        "motor": MotorConfig,
        "motion": MotionConfig,
        "connection": ConnectionConfig,
        "can": CanConfig,
        "serial": SerialConfig,
        "rtt": RttConfig,
    }
    return Config(**{name: _build_section(section_types[name], name, data.get(name)) for name in sections})
