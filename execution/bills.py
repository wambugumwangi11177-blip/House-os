import calendar
from datetime import date, timedelta
from sqlalchemy import select
from app.models import Bill, BillPayment


def add_months(d: date, n: int, day: int | None = None) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(day or d.day, calendar.monthrange(y, m)[1]))


def next_after(b: Bill) -> date | None:
    if b.frequency == "weekly":
        return b.next_due + timedelta(days=7)
    if b.frequency == "monthly":
        return add_months(b.next_due, 1, b.due_day)
    if b.frequency == "yearly":
        return add_months(b.next_due, 12, b.due_day)
    return None  # once


def due_soon(s, days: int = 7) -> list[Bill]:
    cutoff = date.today() + timedelta(days=days)
    return list(s.scalars(select(Bill).where(Bill.active.is_(True), Bill.next_due <= cutoff).order_by(Bill.next_due)))


def mark_paid(s, bill: Bill, user_id: int, amount: float | None = None, paid_on: date | None = None) -> Bill:
    if not bill.active:
        raise ValueError("bill is not active")
    amt = bill.amount if amount is None else float(amount)
    if amt < 0:
        raise ValueError("amount must be >= 0")
    s.add(BillPayment(bill_id=bill.id, amount=amt, paid_on=paid_on or date.today(), user_id=user_id))
    nxt = next_after(bill)
    if nxt is None:
        bill.active = False
    else:
        bill.next_due = nxt
    return bill


def monthly_equivalent(s) -> float:
    total = 0.0
    for b in s.scalars(select(Bill).where(Bill.active.is_(True))):
        total += {"monthly": b.amount, "yearly": b.amount / 12, "weekly": b.amount * 52 / 12}.get(b.frequency, 0)
    return round(total, 2)
