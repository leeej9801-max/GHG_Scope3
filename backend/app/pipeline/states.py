from dataclasses import dataclass

NEEDS_FORM = "needs_form"
NEEDS_NAICS = "needs_naics"
NEEDS_REVIEW = "needs_review"
REVIEWED = "reviewed"
EXCLUDED_ERROR = "excluded_error"


@dataclass(frozen=True)
class StatusInput:
    judgment: str
    needs_form: bool
    naics_code: str | None
    quantity: float | None
    amount: float | None
    method: str | None = None
    error: str | None = None


def decide_status(value: StatusInput) -> str:
    if value.error:
        return EXCLUDED_ERROR
    if value.judgment == "matched" and value.needs_form:
        return NEEDS_FORM
    if value.judgment == "none" and value.method not in {"supplier_specific", "hybrid"}:
        if value.amount is None:
            return EXCLUDED_ERROR
        if not value.naics_code:
            return NEEDS_NAICS
    if value.method == "spend_based" and not value.naics_code:
        return NEEDS_NAICS if value.amount is not None else EXCLUDED_ERROR
    if value.quantity is None and value.amount is None:
        return EXCLUDED_ERROR
    if value.method == "none":
        return EXCLUDED_ERROR
    return NEEDS_REVIEW
