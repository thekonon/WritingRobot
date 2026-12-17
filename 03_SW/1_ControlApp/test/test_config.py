import importlib.util

import pytest

from src.config import DEFAULT_CONFIG_PATH, Config, MotionConfig, RobotConfig, load_config


def _settings_generator():
    """0_Settings/generate.py (not a package: loaded from its path)."""
    spec = importlib.util.spec_from_file_location("settings_generate", DEFAULT_CONFIG_PATH.parent / "generate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
        "motion:\n  max_velocity: 0\n",  # limits must be positive
        "motion:\n  queue_size: 24\n",  # not a power of 2
        "motion:\n  queue_size: 256\n",  # too big for Status_queue's 8 bits
        "motor:\n  invert: [true]\n",  # needs left and right
    ],
)
def test_invalid_config_raises(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        load_config(path)


def test_repository_config_loads():
    config = load_config(DEFAULT_CONFIG_PATH)
    assert config.motor.gear_ratio == 3.75  # 200 x 16 x 3.75 = 12000 steps per arm turn
    assert config.motor.invert == (False, False)
    assert config.motion == MotionConfig(3000, 20000, 200, 32)
    assert config.can.relative is False
    assert config.connection.link == "can"
    assert config.serial.baudrate == 115200
    assert config.rtt.port == 9090


def test_config_is_frozen():
    with pytest.raises(AttributeError):
        RobotConfig().lengths = (1, 1, 1, 1, 1)  # type: ignore[misc]


def test_settings_live_in_0_settings():
    assert DEFAULT_CONFIG_PATH.parent.name == "0_Settings"
    assert DEFAULT_CONFIG_PATH.name == "settings.yaml"


def test_settings_header_is_up_to_date():
    """The firmware's settings.h must match settings.yaml: run python 0_Settings/generate.py."""
    generate = _settings_generator()
    assert generate.SETTINGS_H.read_text(encoding="utf-8") == generate.render(generate.load(DEFAULT_CONFIG_PATH))
    assert generate.main(["--check"]) == 0


def test_settings_header_values():
    text = _settings_generator().render(load_config_dict())
    assert "constexpr int32_t STEPS_PER_ARM_TURN = 12000;" in text
    assert "constexpr uint8_t MOTOR_MICROSTEPPING_LOG2 = 4;" in text
    assert "constexpr uint32_t MOTION_QUEUE_SIZE = 32;" in text


def load_config_dict():
    return _settings_generator().load(DEFAULT_CONFIG_PATH)


@pytest.mark.parametrize(
    "path, value, message",
    [
        (("motor", "gear_ratio"), 3.0001, "not a whole number"),
        (("motor", "microstepping"), 3, "microstepping"),
        (("motion", "queue_size"), 48, "power of 2"),
        (("motion", "acceleration"), -1, "positive"),
        (("motor", "invert"), [True], "2 booleans"),
        (("robot", "lengths"), [1, 2], "5 values"),
    ],
)
def test_settings_generator_rejects_bad_values(path, value, message):
    generate = _settings_generator()
    data = generate.load(DEFAULT_CONFIG_PATH)
    data[path[0]][path[1]] = value
    with pytest.raises(ValueError, match=message):
        generate.render(data)


def test_settings_generator_needs_the_firmware_keys():
    generate = _settings_generator()
    data = generate.load(DEFAULT_CONFIG_PATH)
    del data["motion"]
    with pytest.raises(ValueError, match="motion.max_velocity' is missing"):
        generate.render(data)
