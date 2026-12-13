from datetime import date
from app.models import Audit, Item, Movement
from execution import batches

REASONS = {"use", "waste", "restock", "adjust"}


def signed_delta(reason: str, qty: float) -> float:
    q = float(qty)
    if reason in ("use", "waste"):
        return -abs(q)
    if reason == "restock":
        return abs(q)
    return q  # adjust: caller gives the signed correction


def apply_movement(s, item_id: int, qty: float, reason: str, user_id: int,
                   unit_price: float | None = None, photo_id: int | None = None,
                   expiry_date: date | None = None) -> Item:
    if reason not in REASONS:
        raise ValueError(f"reason must be one of {sorted(REASONS)}")
    item = s.get(Item, item_id, with_for_update=True)
    if item is None:
        raise ValueError("item not found")
    d = round(signed_delta(reason, qty), 4)
    if d == 0:
        raise ValueError("quantity must be non-zero")
    if item.qty + d < -1e-9:
        raise ValueError(f"only {item.qty:g} {item.unit} of {item.name} in stock")
    if expiry_date and reason == "restock" and expiry_date < date.today():
        raise ValueError("expiry date is in the past")
    item.qty = round(item.qty + d, 4)
    if unit_price is not None and (unit_price < 0 or unit_price > 1_000_000):
        raise ValueError("unit price out of range")
    price = unit_price if reason == "restock" else None
    if price:
        item.last_price = price
    s.add(Movement(item_id=item.id, delta=d, reason=reason, user_id=user_id, unit_price=price, photo_id=photo_id))
    if d > 0 and reason == "restock" and expiry_date:
        batches.add(s, item, d, expiry_date)
    elif d < 0:
        batches.consume(s, item, -d)
    batches.sync(s, item)
    s.add(Audit(actor=str(user_id), action="movement", detail={"item": item.name, "delta": d, "reason": reason}))
    return item
