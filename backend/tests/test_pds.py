import pytest

from app.quality.pds import primary_data_share


def test_catena_x_table5_example():
    # S042 표 5: 기여 PCF 10·25·50·15 kgCO2e, PDS 75·25·50·100% → 7.5+6.25+25+15=53.75 → 54%
    result = primary_data_share([(0.75, 10), (0.25, 25), (0.5, 50), (1.0, 15)])
    assert result == pytest.approx(0.5375)
    assert round(result * 100) == 54


def test_weights_by_pcf_share():
    # 설계서 E2 가짜 숫자: A가 PCF의 60%·1차 100%, B가 40%·1차 0% → 60%
    assert primary_data_share([(1.0, 60), (0.0, 40)]) == pytest.approx(0.6)


def test_negative_contribution_uses_absolute_value():
    # 7.2.4절: 음수 기여도 절댓값으로 가중한다. 순합(0)으로 나누면 0으로 나누거나 비율이 깨진다
    assert primary_data_share([(1.0, 1), (0.0, -1)]) == pytest.approx(0.5)


def test_bounds_hold_with_negative_contributions():
    result = primary_data_share([(1.0, 5), (1.0, -3), (0.5, 2)])
    assert 0 <= result <= 1


def test_zero_total_has_no_share():
    assert primary_data_share([]) is None
    assert primary_data_share([(0.5, 0)]) is None


@pytest.mark.parametrize("bad", [-0.1, 1.1])
def test_pds_out_of_range_rejected(bad):
    with pytest.raises(ValueError):
        primary_data_share([(bad, 10)])
