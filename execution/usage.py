from datetime import timedelta
from sqlalchemy import func, select
from app.db import now
from app.models import Movement


def burn_rate(s, item_id: int, days: int = 14) -> float:
    """Units used per day. Window shrinks for new items so rates aren't understated."""
    t = now()
    total, first = s.execute(
        select(func.coalesce(func.sum(-Movement.delta), 0.0), func.min(Movement.ts)).where(
            Movement.item_id == item_id, Movement.reason == "use", Movement.ts >= t - timedelta(days=days)
        )
    ).one()
    if not total:
        return 0.0
    window = max(1, min(days, (t - first).days + 1))
    return float(total) / window


def days_of_cover(qty: float, rate: float):
    return None if rate <= 0 else qty / rate
