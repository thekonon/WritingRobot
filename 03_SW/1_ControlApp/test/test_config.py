import pytest

from src.config import DEFAULT_CONFIG_PATH, Config, RobotConfig, load_config


def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "nope.yaml") == Config()


def test_empty_file_gives_defaults(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("")
    assert load_config(path) == Config()


def test_partial_override(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("robot:\n  lengths: [80, 90, 100, 110, 50]\nmotor:\n  gear_ratio: 4.5\n")
    config = load_config(path)
    assert config.robot.lengths == (80.0, 90.0, 100.0, 110.0, 50.0)
    assert config.robot.initial_position == RobotConfig().initial_position
    assert config.motor.gear_ratio == 4.5
    assert config.motor.steps_per_rev == 200
    assert config.app == Config().app


@pytest.mark.parametrize(
    "text",
    [
        "robot:\n  lenghts: [1, 2, 3, 4, 5]\n",  # typo in key
        "robots:\n  lengths: [1, 2, 3, 4, 5]\n",  # typo in section
        "robot:\n  lengths: [1, 2, 3]\n",  # wrong count
        "robot:\n  lengths: [100, -1, 100, 100, 50]\n",  # negative
        "robot: 5\n",  # not a mapping
        "- just\n- a list\n",  # top level not a mapping
        "app:\n  theme: blue\n",  # unknown theme
        "robot:\n  initial_position: [1, 2, 3]\n",  # position needs x and y
        "connection:\n  link: usb\n",  # unknown link type
        "serial:\n  baud: 9600\n",  # typo in key
    ],
)
def test_invalid_config_raises(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        load_config(path)


def test_repository_config_loads():
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.motor.gear_ratio == 3
    assert config.can.relative is False
    assert config.connection.link == "can"
    assert config.serial.baudrate == 115200
    assert config.rtt.port == 9090


def test_config_is_frozen():
    with pytest.raises(AttributeError):
        RobotConfig().lengths = (1, 1, 1, 1, 1)  # type: ignore[misc]
