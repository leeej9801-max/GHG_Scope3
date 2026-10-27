"""Small, dependency-free descriptive metrics for evaluation reports."""
from math import sqrt
from statistics import mean, median, quantiles


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float | None, float | None, float | None]:
    if n == 0:
        return None, None, None
    if not 0 <= k <= n:
        raise ValueError("k는 0 이상 n 이하이어야 합니다")
    p = k / n
    denominator = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denominator
    margin = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denominator
    return p, max(0.0, center - margin), min(1.0, center + margin)


def describe(values) -> dict:
    data = sorted(float(value) for value in values)
    if not data:
        return {key: None for key in ("mean", "median", "p25", "p75", "min", "max")} | {"n": 0}
    if len(data) == 1:
        p25 = p75 = data[0]
    else:
        p25, p75 = quantiles(data, n=4, method="inclusive")[0::2]
    return {"n": len(data), "mean": mean(data), "median": median(data), "p25": p25,
            "p75": p75, "min": data[0], "max": data[-1]}


def small_sample(n: int) -> bool:
    return n < 10
