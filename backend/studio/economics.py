from __future__ import annotations

from decimal import Decimal, ROUND_CEILING


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def evaluate_economics(payload: dict) -> dict:
    customer = (
        _d(payload.get("customer_labor_saved"))
        + _d(payload.get("customer_loss_avoided"))
        - _d(payload.get("customer_new_cost"))
    )
    company = (
        _d(payload.get("company_margin"))
        + _d(payload.get("company_avoided_service"))
        - _d(payload.get("company_new_cost"))
    )
    fixed = _d(payload.get("fixed_investment"))
    months = int(payload.get("payback_months") or 12)
    sites_needed = None
    payback = None
    if company > 0 and months > 0:
        sites_needed = int((fixed / (Decimal(months) * company)).to_integral_value(rounding=ROUND_CEILING))
        if fixed > 0:
            payback = float((fixed / company).quantize(Decimal("0.1")))
    return {
        "customer_monthly": float(customer),
        "company_monthly": float(company),
        "fixed_investment": float(fixed),
        "payback_months_required": months,
        "company_payback_months": payback,
        "sites_needed": sites_needed,
        "recommend_invest": company > 0,
        "rule": "公司侧月净贡献不大于零时，不给回收月份。客户侧与公司侧收益分开列示，同一笔补扫人工不得重复计价。",
    }
