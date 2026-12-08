from kbqa.cleaning import parse_amount, parse_qty


def test_non_finite_and_fractional_values_are_rejected():
    for value in ("Infinity", "-Infinity", "NaN", "sNaN"):
        assert parse_amount(value) == (None, "bad")
        assert parse_qty(value) is None
    for value in ("1.1", "-1.9", "0.5"):
        assert parse_qty(value) is None
    assert parse_qty("2.0") == 2
    assert parse_qty("02") == 2
