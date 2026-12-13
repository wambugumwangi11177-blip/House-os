"""Owner tools and staff attendance. All data belongs to the authenticated household."""

import base64
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
import io, os, re
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.auth import current_user, get_db, owner_only
from app.models import Attendance, Bill, Item, User, Routine
from app.routes_work import once, audit
from app.routes_tools import Scan, scan
from app.db import now
from execution import bills, intelligence, routines, settings
from orchestration import llm

r = APIRouter(prefix="/api/work/plus")


def private(db):
    if db.info.get("demo"):
        raise HTTPException(403, "Unavailable for sample homes")


@r.get("/status")
def status(db=Depends(get_db), u=Depends(owner_only)):
    live = not db.info.get("demo")
    return dict(
        cloud=llm.enabled_for(db),
        daraja=live and not db.info.get("home") and daraja_ready(),
        dispatch=live
        and not db.info.get("home")
        and all(
            os.getenv(k)
            for k in ("TWILIO_ACCOUNT_SID", "TWILIO_FROM", "TWILIO_AUTH_TOKEN")
        ),
        push=live and bool(os.getenv("VAPID_PRIVATE_KEY")),
        jobs=live and os.getenv("HOUSE_JOBS") == "1",
    )


@r.get("/risk")
def risk(db=Depends(get_db), u=Depends(owner_only)):
    return intelligence.forecast(db)


@r.get("/hours")
def hours(db=Depends(get_db), u=Depends(current_user)):
    if u.role == "guest":
        raise HTTPException(403, "Staff only")
    rows = (
        select(Attendance, User.name)
        .join(User, Attendance.staff == User.id)
        .where(
            (Attendance.started >= now() - timedelta(days=30))
            | Attendance.ended.is_(None)
        )
    )
    if u.role != "owner":
        rows = rows.where(Attendance.staff == u.id)
    history = [
        dict(
            name=name,
            start=a.started.isoformat() + "Z",
            end=a.ended.isoformat() + "Z" if a.ended else None,
            seconds=int((a.ended - a.started).total_seconds()) if a.ended else None,
            me=a.staff == u.id,
        )
        for a, name in db.execute(rows.order_by(Attendance.id.desc()))
    ]
    return history


@r.post("/clock/{action}")
def clock(action: Literal["in", "out"], db=Depends(get_db), u=Depends(current_user)):
    if u.role == "guest":
        raise HTTPException(403, "Staff only")
    db.get(User, u.id, with_for_update=True)
    row = db.scalar(
        select(Attendance).where(Attendance.active_user == u.id).with_for_update()
    )
    if (row is None) != (action == "in"):
        raise HTTPException(409, "Already clocked " + action)
    if row:
        row.ended = now()
        row.active_user = None
    else:
        db.add(Attendance(staff=u.id, active_user=u.id))
    audit(db, u, "clock " + action, title=u.name)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Already clocked in")
    return {"ok": True}


class Repeat(BaseModel):
    staff: int
    title: str = Field(min_length=1, max_length=100)
    place: str = Field(min_length=1, max_length=100)
    interval: int = Field(ge=1, le=365)
    due: date
    key: str = Field(min_length=10, max_length=100)


@r.get("/routines")
def list_routines(db=Depends(get_db), u=Depends(owner_only)):
    return [
        dict(
            id=x.id,
            title=x.title,
            staff=user.name,
            place=x.place,
            due=x.due,
            interval=x.interval,
            enabled=x.enabled,
        )
        for x, user in db.execute(
            select(Routine, User)
            .join(User, Routine.staff == User.id)
            .order_by(Routine.id.desc())
        )
    ]


@r.post("/routines")
def repeat(b: Repeat, db=Depends(get_db), u=Depends(owner_only)):
    member = db.get(User, b.staff)
    if (
        not member
        or member.role in ("guest", "disabled")
        or not b.title.strip()
        or not b.place.strip()
        or not date.today() <= b.due <= date.today() + timedelta(days=3650)
    ):
        raise HTTPException(
            422, "Choose an active team member, task, location and upcoming start date"
        )
    once(db, u, b.key)
    db.add(Routine(**b.model_dump(exclude={"key"})))
    db.flush()
    made = routines.materialize(db, date.today())
    audit(db, u, "routine created", title=b.title)
    db.commit()
    return {"created": made}


@r.post("/routines/{id}/{action}")
def toggle(
    id: int,
    action: Literal["pause", "resume"],
    db=Depends(get_db),
    u=Depends(owner_only),
):
    x = db.get(Routine, id, with_for_update=True)
    if not x:
        raise HTTPException(404, "Unknown routine")
    if action == "resume" and db.get(User, x.staff).role == "disabled":
        raise HTTPException(422, "Create another routine for an active member")
    x.enabled = action == "resume"
    if x.enabled:
        routines.materialize(db, date.today())
    audit(db, u, "routine " + action, title=x.title)
    db.commit()
    return {"ok": True}


class Match(BaseModel):
    reference: str = Field(pattern=r"^[A-Z0-9]{10}$")
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    paid: date
    bill_id: int
    due: date
    confirm: bool = False


@r.post("/reconcile")
def reconcile(b: Match, db=Depends(get_db), u=Depends(owner_only)):
    bill = db.get(Bill, b.bill_id, with_for_update=True)
    if not bill or not bill.active or bill.next_due != b.due:
        raise HTTPException(409, "Bill has changed. Refresh first.")
    if b.paid > date.today() or Decimal(str(bill.amount)) != b.amount:
        raise HTTPException(422, "Check the payment date and exact bill amount.")
    if b.confirm:
        once(db, u, "mpesa:" + b.reference)
        bills.mark_paid(db, bill, u.id, float(b.amount), b.paid)
        audit(
            db,
            u,
            "M-Pesa manual match",
            title=bill.name + " · ending " + b.reference[-4:],
            due=str(b.due),
            amount=float(b.amount),
        )
        db.commit()
    return dict(name=bill.name, amount=b.amount, confirmed=b.confirm)


@r.post("/shelf")
def shelf(b: Scan, db=Depends(get_db), u=Depends(owner_only)):
    private(db)
    from PIL import Image, ImageOps
    import zxingcpp

    try:
        with Image.open(
            io.BytesIO(base64.b64decode(b.image.split(",")[-1], validate=True)),
            formats=["JPEG", "PNG"],
        ) as img:
            if img.width * img.height > 5000000:
                raise ValueError
            codes = zxingcpp.read_barcodes(ImageOps.exif_transpose(img).convert("L"))
    except Exception:
        raise HTTPException(422, "Use a smaller, clear JPG or PNG")
    seen = Counter()
    unmatched = 0
    for barcode in codes:
        code = barcode.text
        key = (
            settings.get(db, "barcode_" + code)
            if re.fullmatch("[0-9]{1,18}", code)
            else None
        )
        if key:
            seen[int(key)] += 1
        else:
            unmatched += 1
    labels = Counter()
    if not seen:
        text = scan(b, db, u)["text"].casefold()
        claimed = []
        for it in db.scalars(
            select(Item).order_by(func.length(Item.name).desc()).limit(500)
        ):
            for hit in re.finditer(
                r"(?<!\w)" + re.escape(it.name.casefold()) + r"(?!\w)", text
            ):
                if not any(a < hit.end() and hit.start() < z for a, z in claimed):
                    labels[it.id] += 1
                    claimed.append(hit.span())
    matches = []
    for id, count in (seen or labels).items():
        item = db.get(Item, id)
        if item:
            matches.append(
                dict(
                    id=id,
                    name=item.name,
                    unit=item.unit,
                    expected=item.qty,
                    count=count,
                )
            )
    return dict(
        matches=matches,
        method="barcodes" if seen else "printed labels",
        unmatched=unmatched,
    )


def daraja_ready():
    return all(
        os.getenv("MPESA_" + k) for k in ("KEY", "SECRET", "SHORTCODE", "PASSKEY")
    )


class QueryCheckout(BaseModel):
    checkout: str = Field(pattern=r"^[A-Za-z0-9_-]{8,100}$")


@r.post("/checkout")
def checkout(b: QueryCheckout, db=Depends(get_db), u=Depends(owner_only)):
    """Read-only STK status for the hosting merchant. Never authorizes or settles a bill."""
    private(db)
    if db.info.get("home") or not daraja_ready():
        raise HTTPException(403, "Merchant lookup is not configured here")
    import httpx
    from datetime import datetime
    from zoneinfo import ZoneInfo

    live = os.getenv("MPESA_ENV") == "production"
    base = "https://api.safaricom.co.ke" if live else "https://sandbox.safaricom.co.ke"
    try:
        with httpx.Client(base_url=base, timeout=10) as client:
            token = (
                client.get(
                    "/oauth/v1/generate?grant_type=client_credentials",
                    auth=(os.environ["MPESA_KEY"], os.environ["MPESA_SECRET"]),
                )
                .raise_for_status()
                .json()["access_token"]
            )
            stamp = datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")
            code = os.environ["MPESA_SHORTCODE"]
            pw = base64.b64encode(
                (code + os.environ["MPESA_PASSKEY"] + stamp).encode()
            ).decode()
            data = (
                client.post(
                    "/mpesa/stkpushquery/v1/query",
                    headers={"Authorization": "Bearer " + token},
                    json=dict(
                        BusinessShortCode=code,
                        Password=pw,
                        Timestamp=stamp,
                        CheckoutRequestID=b.checkout,
                    ),
                )
                .raise_for_status()
                .json()
            )
            if data.get("CheckoutRequestID") != b.checkout:
                raise ValueError
            result = str(data.get("ResultCode", ""))
    except Exception:
        raise HTTPException(502, "Status unavailable. Check the merchant dashboard.")
    return dict(
        environment="production" if live else "sandbox",
        status="successful" if result == "0" else "not confirmed",
    )


class Stop(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


@r.post("/route")
def route(stops: list[Stop], u=Depends(owner_only)):
    import math

    if not 2 <= len(stops) <= 10:
        raise HTTPException(422, "Use a start point and up to nine destinations")

    def distance(a, b):
        x, y = stops[a], stops[b]
        v = (
            math.sin(math.radians(x.lat - y.lat) / 2) ** 2
            + math.cos(math.radians(x.lat))
            * math.cos(math.radians(y.lat))
            * math.sin(math.radians(x.lon - y.lon) / 2) ** 2
        )
        return 12742 * math.asin(min(1, math.sqrt(v)))

    from functools import lru_cache

    @lru_cache(None)
    def tour(i, remaining):
        if not remaining:
            return distance(i, 0), [0]
        return min(
            (distance(i, j) + cost, [j] + path)
            for j in remaining
            for cost, path in [tour(j, remaining - {j})]
        )

    cost, path = tour(0, frozenset(range(1, len(stops))))
    return dict(km=round(cost, 2), order=[stops[i].name for i in [0] + path])


@r.get("/briefing")
def briefing(db=Depends(get_db), u=Depends(owner_only)):
    from execution.steward import summary

    return summary(db)


@r.post("/taste/{recipe_id}/{choice}")
def taste(
    recipe_id: int,
    choice: Literal["favorite", "avoid", "neutral"],
    db=Depends(get_db),
    u=Depends(owner_only),
):
    from app.models import Recipe

    if not db.get(Recipe, recipe_id):
        raise HTTPException(404, "Unknown recipe")
    settings.put(db, "taste_" + str(recipe_id), choice)
    db.commit()
    return {"choice": choice}


@r.get("/accuracy/{days}")
def forecast_accuracy(days: int, db=Depends(get_db), u=Depends(owner_only)):
    from execution.accuracy import report, HORIZONS

    if days not in HORIZONS:
        raise HTTPException(422, "Choose 7, 30 or 90 days")
    return report(db, days)
