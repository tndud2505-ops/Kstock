from __future__ import annotations


def compute_unrealized_pct(avg_price: float, current_price: float) -> float:
    if avg_price <= 0:
        return 0.0
    return (current_price / avg_price - 1.0) * 100.0
