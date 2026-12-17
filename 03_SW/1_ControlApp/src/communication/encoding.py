"""Angle → CAN byte encoders, ported from the legacy gui/control/_helpers.py.

Interim format (degrees). MotorCAN.csv defines Set_motors in steps; the
CSV-based protocol replaces this in proposal P-05.
"""


class Calculations:
    _FROM_MIN_VALUE: int = 0
    _FROM_MAX_VALUE: int = 360
    _MIN_VALUE: int = 0
    _MAX_VALUE: int = 360

    @classmethod
    def map_to_data(cls, value: float) -> list[int]:
        return cls.value_to_hex_2(cls.map_value(value))

    @classmethod
    def map_value(cls, value: float) -> float:
        return cls._map_value(
            value,
            cls._FROM_MIN_VALUE,
            cls._FROM_MAX_VALUE,
            cls._MIN_VALUE,
            cls._MAX_VALUE,
        )

    @staticmethod
    def _map_value(value: float, from_min: float, from_max: float, to_min: float, to_max: float) -> float:
        if from_max < from_min:
            raise ValueError("Max must be bigger - from")
        if to_max < to_min:
            raise ValueError("Max must be bigger - to")
        ratio = value / (from_max - from_min)
        return to_min + ratio * (to_max - to_min)

    @staticmethod
    def value_to_hex(value: float) -> list[int]:
        """Old format: [sign, int_hi, int_lo, 2 decimal digits], e.g. 347.36 -> [0, 1, 91, 36]."""
        before_decimal = abs(int(value))
        after_decimal = int(abs(value) % 1 * 100)
        if before_decimal > 2**16:
            raise ValueError("Too large number to be sent")
        if after_decimal > 2**8:  # pragma: no cover - unreachable: after_decimal is at most 99
            raise ValueError("Too large number to be sent")
        sign = 0 if value >= 0 else 1
        return [sign, before_decimal >> 8, before_decimal & 0xFF, after_decimal]

    @staticmethod
    def value_to_hex_2(value: float) -> list[int]:
        """Motor rotation in degrees → 4 bytes (issue #7).

        The value is wrapped to [0, 360), then split into the whole part and
        4 decimal digits, each sent as big-endian uint16:
        312.1234564 -> 312 = 0x0138, 1234 = 0x04D2 -> [0x01, 0x38, 0x04, 0xD2]
        """
        value = value % 360
        whole_part = int(value)
        decimal_part = int((value - whole_part + 1e-7) * 10000)
        return [whole_part >> 8, whole_part & 0xFF, decimal_part >> 8, decimal_part & 0xFF]
