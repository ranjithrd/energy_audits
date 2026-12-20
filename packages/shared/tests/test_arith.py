from shared import safe_eval, unknown_literals


def test_a_fully_displaced_fuel_is_a_real_zero_not_an_invented_number():
    # 23 fuel-switch DPRs were excluded because "coal_after = 0" was rejected as a made-up figure.
    assert unknown_literals("0") == []
    assert unknown_literals("fo_base_consumption*0") == []
    assert safe_eval("fo_base_consumption*0", {"fo_base_consumption": 5.0}) == 0
    assert unknown_literals("coal_kg*0.85") == [0.85]
