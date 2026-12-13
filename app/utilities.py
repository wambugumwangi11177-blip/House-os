"""Track physical use separately from purchases and cash payments."""

from datetime import datetime, timedelta, date
from decimal import Decimal
import hashlib
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.auth import get_db, owner_only
from app.models import UtilityEvent as Event, Bill, User
from app.routes_work import once, audit
from execution import bills, settings

router = APIRouter(prefix="/api/utilities")


def local_now():
    return datetime.now(ZoneInfo("Africa/Nairobi")).replace(tzinfo=None)


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    service: Literal["electricity", "water"]
    kind: Literal["reading", "balance", "load", "payment", "reset"]
    at: datetime
    units: Decimal | None = Field(None, ge=0, le=100000000, decimal_places=4)
    amount: Decimal | None = Field(None, gt=0, le=100000000, decimal_places=2)
    reference: str = Field("", pattern=r"^[A-Za-z0-9]{0,16}$")
    bill_id: int | None = None
    due: date | None = None
    source: Literal["manual", "message", "photo"] = "manual"
    key: str = Field(min_length=10, max_length=100)


def describe(x):
    return dict(
        id=x.id,
        at=x.at.isoformat(timespec="minutes"),
        kind=x.kind,
        amount=x.amount,
        units=x.units,
        source=x.source,
        linked=x.bill_id is not None,
    )


def summarize(db, service, interval_limit=90):
    events = list(
        db.scalars(
            select(Event)
            .where(Event.service == service, Event.void.is_(False))
            .order_by(Event.at, Event.id)
        )
    )
    now = local_now()
    month = now.date().replace(day=1)
    unit = "kWh" if service == "electricity" else "m³"
    paid = sum(x.amount or 0 for x in events if x.at.date() >= month)
    loads = [x for x in events if x.kind == "load"]
    bought = sum(x.units for x in loads if x.at.date() >= month)
    # Each reading closes an interval. Discard the old baseline when the meter changes.
    base = None
    added = 0
    pending = []
    intervals = []
    flags = []
    for x in events:
        if x.kind == "payment":
            continue
        if x.kind == "reset":
            base = None
            added = 0
            pending = []
            intervals = []
            flags = []
            continue
        if x.kind == "load":
            added += x.units
            pending.append(x)
            continue
        if base and base.kind == x.kind:
            days = (x.at - base.at).total_seconds() / 86400
            used = round(
                x.units - base.units
                if x.kind == "reading"
                else base.units + added - x.units,
                5,
            )
            if (
                days <= 0
                or used < 0
                or (
                    x.kind == "balance"
                    and any(l.at in (base.at, x.at) for l in pending)
                )
            ):
                flags.append(
                    "Check readings and top-ups near "
                    + x.at.strftime("%d %b")
                    + ". This interval is excluded."
                )
                intervals = []
            else:
                intervals.append(
                    dict(
                        start=base.at.isoformat(timespec="minutes"),
                        end=x.at.isoformat(timespec="minutes"),
                        days=days,
                        used=used,
                        rate=round(used / days, 3),
                        loaded=round(added, 4),
                    )
                )
        elif base:
            intervals = []
        base = x
        added = 0
        pending = []
    # Use complete observed intervals only. Do not average unequal durations equally.
    recent = [
        i
        for i in intervals
        if datetime.fromisoformat(i["end"]) > now - timedelta(days=30)
    ]
    span = sum(i["days"] for i in recent)
    rate = sum(i["used"] for i in recent) / span if span >= 1 else None
    age = (now - base.at).total_seconds() / 86400 if base else None
    remaining = cover = None
    if base and base.kind == "balance" and rate is not None:
        remaining = round(max(0, base.units + added - age * rate), 3)
        cover = round(remaining / rate, 1) if rate > 0 else None
    if age is not None and age > 7:
        flags.append(
            "Reading over a week old. Check the meter before relying on estimates."
        )
    if len(recent) >= 4:
        prev = recent[:-1]
        typical = sum(i["used"] for i in prev) / sum(i["days"] for i in prev)
        if typical and recent[-1]["days"] >= 1 and recent[-1]["rate"] > 1.35 * typical:
            flags.append(
                "Latest daily use is over 35% above the earlier average. Check the reading and recent household activity."
            )
    residents = settings.get_float(db, "household_size")
    return dict(
        service=service,
        unit=unit,
        paid=round(paid, 2),
        loaded=round(bought, 3),
        last=describe(base) if base else None,
        span=round(span, 2),
        daily=round(rate, 3) if rate is not None else None,
        per_person=round(rate * (1000 if service == "water" else 1) / residents, 2)
        if residents and rate is not None
        else None,
        projected=round(rate * 30, 2) if rate is not None else None,
        remaining=remaining,
        cover=cover,
        alerts=flags[-4:],
        intervals=intervals[-interval_limit:],
        history=[describe(x) for x in events[-100:][::-1]],
    )


@router.get("")
def overview(db=Depends(get_db), u=Depends(owner_only)):
    return {s: summarize(db, s) for s in ("electricity", "water")}


@router.post("")
def create(b: Reading, db=Depends(get_db), u=Depends(owner_only)):
    at = b.at
    if (
        at.tzinfo is not None
        or at > local_now() + timedelta(minutes=1)
        or at.year < 2000
    ):
        raise HTTPException(422, "Use a past or current Nairobi date and time.")
    at = at.replace(second=0, microsecond=0)
    if (b.units is not None) != (b.kind in ("load", "reading", "balance")) or (
        b.kind == "load" and not b.units
    ):
        raise HTTPException(422, "Check the meter units.")
    if (
        (b.amount is not None and b.kind not in ("payment", "load"))
        or (b.kind == "payment" and b.amount is None)
        or (b.reference and not b.amount)
    ):
        raise HTTPException(
            422, "Only payments and paid top-ups can include an amount."
        )
    db.get(User, u.id, with_for_update=True)
    once(db, u, "utility-" + b.key)
    if b.reference:
        once(db, u, "mpesa:" + b.reference.upper())
    if b.bill_id is not None:
        bill = db.get(Bill, b.bill_id, with_for_update=True)
        if (
            not bill
            or not bill.active
            or b.due != bill.next_due
            or not b.amount
            or Decimal(str(bill.amount)) != b.amount
        ):
            raise HTTPException(
                409, "Match the current bill amount and due date before confirming."
            )
        bills.mark_paid(db, bill, u.id, float(b.amount), at.date())
    if b.kind in ("reading", "balance", "reset", "load"):
        same = db.scalar(
            select(Event).where(
                Event.service == b.service,
                Event.at == at,
                Event.void.is_(False),
                Event.kind != "payment",
            )
        )
        if same:
            raise HTTPException(
                409,
                "Separate meter entries by at least one minute so the sequence is clear.",
            )
    fingerprint = hashlib.sha256(
        f"{b.service}/{at}/{b.kind}/{float(b.units or 0)}/{float(b.amount or 0)}".encode()
    ).hexdigest()
    e = Event(
        service=b.service,
        at=at,
        kind=b.kind,
        units=b.units,
        amount=b.amount,
        actor=u.id,
        source=b.source,
        bill_id=b.bill_id,
        fingerprint=fingerprint,
    )
    db.add(e)
    audit(db, u, "utility logged", title=b.service + " · " + b.kind)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Matching entry already recorded.")
    return describe(e)


@router.post("/{id}/void")
def void(id: int, db=Depends(get_db), u=Depends(owner_only)):
    row = db.get(Event, id, with_for_update=True)
    if not row or row.void or row.bill_id is not None:
        raise HTTPException(409, "Linked bill payments cannot be reversed here.")
    row.void = True
    row.fingerprint = None
    audit(db, u, "utility voided", title=row.service, record=id)
    db.commit()
    return {"ok": True}
