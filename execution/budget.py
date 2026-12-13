from datetime import timedelta
from sqlalchemy import select
from app.db import now
from app.models import Draft, Item, Movement
from execution import settings


def spend(s, days: int = 7) -> float:
    since = now() - timedelta(days=days)
    rows = s.scalars(select(Movement).where(Movement.reason == "restock", Movement.unit_price.is_not(None), Movement.ts >= since))
    return round(sum(m.delta * m.unit_price for m in rows), 2)


def estimate_lines(s, lines: list[dict]) -> tuple[float, int]:
    """Estimated KES total from last known prices, and how many lines have no price yet."""
    total, unpriced = 0.0, 0
    for l in lines:
        it = s.get(Item, l["item_id"])
        if it and it.last_price:
            total += l["qty"] * it.last_price
        else:
            unpriced += 1
    return round(total, 2), unpriced


def status(s) -> dict:
    budget = settings.get_float(s, "weekly_budget")
    spent = spend(s, 7)
    d = s.scalar(select(Draft).where(Draft.kind == "order", Draft.status == "draft"))
    est, unpriced = estimate_lines(s, d.payload.get("lines", [])) if d else (0.0, 0)
    return {"weekly_budget": budget, "spent_7d": spent,
            "remaining": None if budget is None else round(budget - spent, 2),
            "open_order_estimate": est, "unpriced_lines": unpriced,
            "free_delivery_min": settings.get_float(s, "free_delivery_min", 600.0),
            "household_size": settings.get_float(s, "household_size")}


def config(s) -> dict:
    """Text settings (kept out of the numeric status that is sent to the LLM)."""
    return {"pickup_location": settings.get(s, "pickup_location", ""), "delivery_address": settings.get(s, "delivery_address", ""),
            "house_phone": settings.get(s, "house_phone", ""), "default_fulfilment": settings.get(s, "default_fulfilment", "self")}
