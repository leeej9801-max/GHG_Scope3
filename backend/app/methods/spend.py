"""지출 기반 배출량 계산."""

from math import isfinite

from app.methods.calc import CalcResult, _number


def calc_spend_based(amount, currency, report_year, kgco2e_per_usd, usd_year, fx_krw_per_usd, fx_source, price_index=None) -> CalcResult:
    amount = _number(amount, "금액")
    factor = _number(kgco2e_per_usd, "배출계수")
    fx = _number(fx_krw_per_usd, "환율")
    if fx <= 0:
        raise ValueError("환율은 0보다 커야 합니다")
    if not isinstance(currency, str):
        raise ValueError("지원하지 않는 통화입니다")
    currency = currency.strip().upper()
    if currency == "KRW":
        usd_amount = amount / fx
    elif currency == "USD":
        usd_amount = amount
    else:
        raise ValueError(f"지원하지 않는 통화: {currency}")
    if not isfinite(usd_amount):
        raise ValueError("USD 환산 금액은 유한한 숫자여야 합니다")

    ratio = 1.0
    if report_year != usd_year:
        if price_index is None or report_year not in price_index or usd_year not in price_index:
            raise ValueError("물가 지수 필요")
        base_index = _number(price_index[usd_year], "기준연도 물가 지수")
        report_index = _number(price_index[report_year], "보고연도 물가 지수")
        if base_index <= 0 or report_index <= 0:
            raise ValueError("물가 지수는 0보다 커야 합니다")
        ratio = base_index / report_index
    emissions = usd_amount * ratio * factor
    if not isfinite(emissions):
        raise ValueError("계산 결과가 유한한 숫자가 아닙니다")
    formula = (f"{amount:.10g} {currency}" + (f" ÷ {fx:.10g} KRW/USD" if currency == "KRW" else "") +
               f" × 보정비율 {ratio:.10g} × {factor:.10g} kgCO2e/USD = {emissions:.10g} kgCO2e")
    return CalcResult(
        method="spend_based", kgco2e=emissions, formula=formula,
        inputs={"amount": amount, "currency": currency, "usd_amount": usd_amount, "report_year": report_year,
                "kgco2e_per_usd": factor, "usd_year": usd_year, "fx_krw_per_usd": fx,
                "fx_source": fx_source, "price_adjustment_ratio": ratio},
        complete=True, missing=[],
        assumptions=[f"환율 출처: {fx_source} ({fx:.10g} KRW/USD)",
                     f"물가 보정: {usd_year} USD → {report_year}년, 비율 {ratio:.10g}"],
    )
