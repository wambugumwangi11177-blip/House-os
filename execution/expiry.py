from datetime import date, timedelta
from sqlalchemy import select
from app.models import ExpiryBatch, Item


def expiring_batches(s, within_days: int = 3) -> list[dict]:
    """Batches expiring within N days, including already expired ones."""
    cutoff = date.today() + timedelta(days=within_days)
    q = (select(ExpiryBatch, Item).join(Item, Item.id == ExpiryBatch.item_id)
         .where(ExpiryBatch.qty > 0, ExpiryBatch.expiry_date <= cutoff).order_by(ExpiryBatch.expiry_date))
    return [{"batch_id": b.id, "item_id": i.id, "name": i.name, "unit": i.unit, "qty": b.qty,
             "expiry_date": b.expiry_date.isoformat(), "expired": b.expiry_date < date.today()} for b, i in s.execute(q)]


def expiring(s, within_days: int = 3) -> list[Item]:
    seen, out = set(), []
    for b in expiring_batches(s, within_days):
        if b["item_id"] not in seen:
            seen.add(b["item_id"])
            out.append(s.get(Item, b["item_id"]))
    return out
