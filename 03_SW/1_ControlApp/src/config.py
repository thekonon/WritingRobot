"""Application configuration: defaults in code, overridable by config.yaml."""

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_PATH: Path = Path(__file__).resolve().parent.parent / "config.yaml"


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
    gear_ratio: float = 3.0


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
    firmware_dir: str = "../2_Firmware"  # holds openocd.cfg + rtt_server.cfg; relative to config.yaml


@dataclass(frozen=True)
class Config:
    app: AppConfig = field(default_factory=AppConfig)
    robot: RobotConfig = field(default_factory=RobotConfig)
    motor: MotorConfig = field(default_factory=MotorConfig)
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
    """Load config.yaml; a missing file or missing keys fall back to the defaults."""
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
        "connection": ConnectionConfig,
        "can": CanConfig,
        "serial": SerialConfig,
        "rtt": RttConfig,
    }
    return Config(**{name: _build_section(section_types[name], name, data.get(name)) for name in sections})
