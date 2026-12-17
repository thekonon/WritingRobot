from src.communication.encoding import Calculations

def test_map_to_data():
    from_value_min = Calculations._FROM_MIN_VALUE
    from_value_max = Calculations._FROM_MAX_VALUE
    to_value_min = Calculations._MIN_VALUE
    to_value_max = Calculations._MAX_VALUE
    
    assert Calculations.map_value(from_value_min) == to_value_min
    assert Calculations.map_value(from_value_max) == to_value_max
    
def test_value_to_hex():
    assert Calculations.value_to_hex(347.36) == [0, 1, 91, 36]
    assert Calculations.value_to_hex(-347.36) == [1, 1, 91, 36]
    assert Calculations.value_to_hex(0) == [0,0,0,0]

def test_value_to_hex_2():
    # Normal cases
    assert Calculations.value_to_hex_2(312.1234564) == [1, 56, 4, 210]
    assert Calculations.value_to_hex_2(0) == [0, 0, 0, 0]
    assert Calculations.value_to_hex_2(360) == [0, 0, 0, 0]
    assert Calculations.value_to_hex_2(720) == [0, 0, 0, 0]
    assert Calculations.value_to_hex_2(180) == [0, 180, 0, 0]
    
    # Edge cases
    assert Calculations.value_to_hex_2(359.9999) == [1, 103, 39, 15]
    assert Calculations.value_to_hex_2(360.0001) == [0, 0, 0, 1]
    assert Calculations.value_to_hex_2(720.0001) == [0, 0, 0, 1]

    # Negative input
    assert Calculations.value_to_hex_2(-90) == [1, 14, 0, 0]

    # Large input
    assert Calculations.value_to_hex_2(1000000) == [1, 24, 0, 0]
