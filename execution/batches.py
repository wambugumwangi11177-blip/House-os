"""Expiry batches. Item.qty stays the source of truth; batches record how much of it has a known expiry.
Stock without a batch is undated. Use/waste consumes the earliest expiry first (FEFO)."""
from datetime import date
from sqlalchemy import select
from app.models import Audit, ExpiryBatch, Item, Movement

EPS = 1e-9


def add(s, item: Item, qty: float, expiry: date):
    s.add(ExpiryBatch(item_id=item.id, qty=round(qty, 4), expiry_date=expiry))
    s.flush()


def consume(s, item: Item, amount: float):
    left = amount
    rows = s.scalars(select(ExpiryBatch).where(ExpiryBatch.item_id == item.id, ExpiryBatch.qty > EPS)
                     .order_by(ExpiryBatch.expiry_date, ExpiryBatch.id)).all()
    for b in rows:
        take = min(b.qty, left)
        b.qty = round(b.qty - take, 4)
        left -= take
        if left <= EPS:
            break


def sync(s, item: Item):
    """Drop empty batches, trim batches if they exceed item.qty (latest expiry first), refresh item.expiry_date."""
    s.flush()
    rows = s.scalars(select(ExpiryBatch).where(ExpiryBatch.item_id == item.id)
                     .order_by(ExpiryBatch.expiry_date, ExpiryBatch.id)).all()
    excess = sum(b.qty for b in rows) - item.qty
    for b in reversed(rows):
        if excess <= EPS:
            break
        cut = min(b.qty, excess)
        b.qty = round(b.qty - cut, 4)
        excess -= cut
    keep = []
    for b in rows:
        if b.qty <= EPS:
            s.delete(b)
        else:
            keep.append(b)
    item.expiry_date = keep[0].expiry_date if keep else None


def for_item(s, item_id: int) -> list[ExpiryBatch]:
    return list(s.scalars(select(ExpiryBatch).where(ExpiryBatch.item_id == item_id, ExpiryBatch.qty > EPS)
                          .order_by(ExpiryBatch.expiry_date, ExpiryBatch.id)))


def discard(s, batch_id: int, user_id: int) -> Item:
    b = s.get(ExpiryBatch, batch_id)
    if not b:
        raise ValueError("batch not found")
    item = s.get(Item, b.item_id)
    qty = b.qty
    item.qty = max(0.0, round(item.qty - qty, 4))
    s.add(Movement(item_id=item.id, delta=-qty, reason="waste", user_id=user_id))
    s.add(Audit(actor=str(user_id), action="discard_batch", detail={"item": item.name, "qty": qty, "expiry": b.expiry_date.isoformat()}))
    s.delete(b)
    sync(s, item)
    return item
