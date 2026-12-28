import pytest

from app.alerts import decide, is_breach

STEADY = [10.0, 10.2, 9.8, 10.1, 9.9] * 4


@pytest.mark.parametrize(
    ("condition", "value", "expected"),
    [("above", 61, True), ("above", 60, False), ("below", 59, True), ("below", 60, False)],
)
def test_limits_are_exclusive(condition, value, expected):
    assert is_breach(condition, 60, value, []) is expected


def test_anomaly_flags_only_unusual_values():
    assert is_breach("anomaly", 3, 14, STEADY)
    assert not is_breach("anomaly", 3, 10.3, STEADY)


def test_anomaly_waits_for_enough_history():
    assert not is_breach("anomaly", 3, 500, STEADY[:5])


def test_anomaly_with_perfectly_flat_history():
    assert is_breach("anomaly", 3, 11, [10.0] * 10)
    assert not is_breach("anomaly", 3, 10, [10.0] * 10)


def test_opens_only_after_consecutive_breaches():
    assert decide("above", 60, 3, [55, 61, 62], is_open=False) is None
    assert decide("above", 60, 3, [55, 61, 62, 63], is_open=False) == "open"


def test_single_normal_reading_does_not_resolve():
    assert decide("above", 60, 3, [61, 62, 63, 55], is_open=True) is None
    assert decide("above", 60, 3, [63, 55, 55, 55], is_open=True) == "resolve"


def test_unknown_condition_is_rejected():
    with pytest.raises(ValueError):
        is_breach("sideways", 1, 1, [])
