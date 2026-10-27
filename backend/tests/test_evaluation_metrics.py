import pytest

from app.evaluation.metrics import describe, small_sample, wilson


def test_wilson_hand_calculation_and_empty_denominator():
    rate, low, high = wilson(5, 10)
    assert rate == 0.5
    assert low == pytest.approx(0.2366, abs=0.0001)
    assert high == pytest.approx(0.7634, abs=0.0001)
    assert wilson(0, 0) == (None, None, None)
    assert small_sample(9) is True and small_sample(10) is False


def test_describe_hand_calculation_and_empty_list():
    assert describe([1, 2, 3, 4]) == {
        "n": 4, "mean": 2.5, "median": 2.5, "p25": 1.75, "p75": 3.25, "min": 1.0, "max": 4.0,
    }
    assert describe([]) == {"n": 0, "mean": None, "median": None, "p25": None,
                           "p75": None, "min": None, "max": None}
