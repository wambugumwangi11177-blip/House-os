"""Home-management routes: photos, chores, bills, appliances, budget, history, meals, guests."""
import base64
import binascii
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from itsdangerous import BadSignature
from pydantic import BaseModel
from sqlalchemy import select

from app.auth import current_user, get_db, owner_only, photo_ser
from app.models import Appliance, Bill, Chore, Item, MealPlan, Movement, Photo, Recipe, User
from execution import appliances, bills, budget, chores, meals, phones, prep, reorder, settings

r = APIRouter(prefix="/api")


def photo_url(db, pid):
    return f"/api/photos/{pid}?t={photo_ser.dumps([db.info.get('home', ''), pid])}" if pid else None


# ---------- photos ----------
class PhotoIn(BaseModel):
    data_url: str


_MAGIC = {"image/jpeg": b"\xff\xd8", "image/png": b"\x89PNG", "image/webp": b"RIFF"}


@r.post("/photos")
def upload_photo(b: PhotoIn, db=Depends(get_db), u=Depends(current_user)):
    try:
        head, data = b.data_url.split(",", 1)
        mime = head.split(";")[0].removeprefix("data:")
        raw = base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(422, "bad image")
    if mime not in _MAGIC or not raw.startswith(_MAGIC[mime]):
        raise HTTPException(422, "only jpeg, png or webp images")
    if len(raw) > 2_000_000:
        raise HTTPException(413, "image too large (max 2 MB)")
    p = Photo(data=raw, mime=mime, user_id=u.id)
    db.add(p)
    db.commit()
    return {"id": p.id}


@r.get("/photos/{id}")
def get_photo(id: int, t: str = Query(...)):
    from app.households import open_home
    try:
        payload = photo_ser.loads(t, max_age=3600)
    except BadSignature:
        raise HTTPException(403, "link expired")
    code, pid = payload if isinstance(payload, list) else ("", payload)
    if pid != id:
        raise HTTPException(403, "invalid photo")
    with open_home(code) as db:
        p = db.get(Photo, id)
        if not p:
            raise HTTPException(404, "not found")
        return Response(p.data, media_type=p.mime, headers={"Cache-Control": "private, no-store"})


def _check_photo(db, pid):
    if pid and not db.get(Photo, pid):
        raise HTTPException(422, "photo not found")


# ---------- chores ----------
class ChoreIn(BaseModel):
    name: str
    frequency: str = "daily"
    day: int = 0
    needs_photo: bool = False


@r.get("/chores/today")
def chores_today(db=Depends(get_db), u=Depends(current_user)):
    out = []
    for row in chores.today_list(db):
        l = row["log"]
        out.append({"chore_id": row["chore_id"], "name": row["name"], "needs_photo": row["needs_photo"],
                    "done": row["done"], "done_by": db.get(User, l.user_id).name if l else None,
                    "note": l.note if l else "", "photo_url": photo_url(db, l.photo_id) if l else None})
    return out


@r.get("/chores/report")
def chores_report(db=Depends(get_db), u=Depends(owner_only)):
    return chores.report(db)


@r.get("/chores")
def chores_all(db=Depends(get_db), u=Depends(owner_only)):
    return [{"id": c.id, "name": c.name, "frequency": c.frequency, "day": c.day, "needs_photo": c.needs_photo}
            for c in db.scalars(select(Chore).where(Chore.active.is_(True)).order_by(Chore.name))]


@r.post("/chores")
def add_chore(b: ChoreIn, db=Depends(get_db), u=Depends(owner_only)):
    if b.frequency not in ("daily", "weekly", "monthly") or not b.name.strip():
        raise HTTPException(422, "frequency must be daily, weekly or monthly, and name is required")
    if b.frequency == "weekly" and not 0 <= b.day <= 6:
        raise HTTPException(422, "weekly day must be 0 (Mon) to 6 (Sun)")
    if b.frequency == "monthly" and not 1 <= b.day <= 28:
        raise HTTPException(422, "monthly day must be 1 to 28")
    c = Chore(name=b.name.strip(), frequency=b.frequency, day=b.day, needs_photo=b.needs_photo)
    db.add(c)
    db.commit()
    return {"id": c.id}


@r.delete("/chores/{id}")
def remove_chore(id: int, db=Depends(get_db), u=Depends(owner_only)):
    c = db.get(Chore, id)
    if not c:
        raise HTTPException(404, "chore not found")
    c.active = False
    db.commit()
    return {"ok": True}


class DoneIn(BaseModel):
    photo_id: Optional[int] = None
    note: str = ""


@r.post("/chores/{id}/done")
def chore_done(id: int, b: DoneIn, db=Depends(get_db), u=Depends(current_user)):
    _check_photo(db, b.photo_id)
    try:
        chores.complete(db, id, u.id, b.photo_id, b.note)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return {"ok": True}


# ---------- bills (owner only) ----------
class BillIn(BaseModel):
    name: str
    amount: float = 0
    frequency: str = "monthly"
    next_due: date
    autopay: bool = False
    notes: str = ""


def _bill_out(b: Bill):
    days = (b.next_due - date.today()).days
    return {"id": b.id, "name": b.name, "amount": b.amount, "frequency": b.frequency, "next_due": b.next_due.isoformat(),
            "autopay": b.autopay, "notes": b.notes, "days_until": days, "overdue": days < 0}


@r.get("/bills")
def bills_list(db=Depends(get_db), u=Depends(owner_only)):
    rows = db.scalars(select(Bill).where(Bill.active.is_(True)).order_by(Bill.next_due)).all()
    return {"bills": [_bill_out(b) for b in rows], "monthly_total": bills.monthly_equivalent(db)}


@r.post("/bills")
def add_bill(b: BillIn, db=Depends(get_db), u=Depends(owner_only)):
    if b.frequency not in ("weekly", "monthly", "yearly", "once") or b.amount < 0 or not b.name.strip():
        raise HTTPException(422, "name required, amount >= 0, frequency weekly/monthly/yearly/once")
    row = Bill(name=b.name.strip(), amount=b.amount, frequency=b.frequency, next_due=b.next_due,
               due_day=b.next_due.day, autopay=b.autopay, notes=b.notes[:200])
    db.add(row)
    db.commit()
    return _bill_out(row)


class PayIn(BaseModel):
    amount: Optional[float] = None


@r.post("/bills/{id}/pay")
def pay_bill(id: int, b: PayIn = PayIn(), db=Depends(get_db), u=Depends(owner_only)):
    row = db.get(Bill, id)
    if not row:
        raise HTTPException(404, "bill not found")
    try:
        bills.mark_paid(db, row, u.id, b.amount)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return _bill_out(row)


@r.delete("/bills/{id}")
def remove_bill(id: int, db=Depends(get_db), u=Depends(owner_only)):
    row = db.get(Bill, id)
    if not row:
        raise HTTPException(404, "bill not found")
    row.active = False
    db.commit()
    return {"ok": True}


# ---------- appliances ----------
class ApplianceIn(BaseModel):
    name: str
    location: str = ""
    purchase_date: Optional[date] = None
    warranty_until: Optional[date] = None
    service_interval_days: Optional[int] = None
    last_service: Optional[date] = None
    contact_name: str = ""
    contact_phone: str = ""
    notes: str = ""


def _appliance_out(a: Appliance):
    sd = appliances.service_due(a)
    return {"id": a.id, "name": a.name, "location": a.location,
            "purchase_date": a.purchase_date.isoformat() if a.purchase_date else None,
            "warranty_until": a.warranty_until.isoformat() if a.warranty_until else None,
            "service_interval_days": a.service_interval_days,
            "last_service": a.last_service.isoformat() if a.last_service else None,
            "service_due": sd.isoformat() if sd else None, "contact_name": a.contact_name,
            "contact_phone": a.contact_phone, "notes": a.notes}


def _phone(p: str) -> str:
    return re.sub(r"[^0-9+ ()-]", "", p)[:30]


@r.get("/appliances")
def appliances_list(db=Depends(get_db), u=Depends(current_user)):
    return [_appliance_out(a) for a in db.scalars(select(Appliance).order_by(Appliance.name))]


@r.get("/appliances/alerts")
def appliance_alerts(db=Depends(get_db), u=Depends(current_user)):
    return appliances.alerts(db)


@r.post("/appliances")
def add_appliance(b: ApplianceIn, db=Depends(get_db), u=Depends(owner_only)):
    if not b.name.strip() or (b.service_interval_days is not None and b.service_interval_days <= 0):
        raise HTTPException(422, "name required; service interval must be positive")
    a = Appliance(**b.model_dump() | {"name": b.name.strip(), "contact_phone": _phone(b.contact_phone)})
    db.add(a)
    db.commit()
    return _appliance_out(a)


@r.post("/appliances/{id}/serviced")
def appliance_serviced(id: int, db=Depends(get_db), u=Depends(owner_only)):
    a = db.get(Appliance, id)
    if not a:
        raise HTTPException(404, "appliance not found")
    a.last_service = date.today()
    db.commit()
    return _appliance_out(a)


@r.delete("/appliances/{id}")
def remove_appliance(id: int, db=Depends(get_db), u=Depends(owner_only)):
    a = db.get(Appliance, id)
    if not a:
        raise HTTPException(404, "appliance not found")
    db.delete(a)
    db.commit()
    return {"ok": True}


# ---------- budget & settings ----------
class SettingsIn(BaseModel):
    weekly_budget: Optional[float] = None
    household_size: Optional[int] = None
    free_delivery_min: Optional[float] = None
    pickup_location: Optional[str] = None
    delivery_address: Optional[str] = None
    house_phone: Optional[str] = None
    default_fulfilment: Optional[str] = None


def _full_status(db):
    return budget.status(db) | budget.config(db)


@r.get("/budget")
def budget_status(db=Depends(get_db), u=Depends(owner_only)):
    return _full_status(db)


@r.put("/settings")
def put_settings(b: SettingsIn, db=Depends(get_db), u=Depends(owner_only)):
    for k, v in b.model_dump(exclude_none=True).items():
        if isinstance(v, str):
            v = v.strip()
            if len(v) > 150:
                raise HTTPException(422, f"{k} is too long")
            if k == "default_fulfilment" and v not in ("self", "boda"):
                raise HTTPException(422, "default_fulfilment must be self or boda")
            if k == "house_phone" and v:
                try:
                    v = phones.normalize(v)
                except ValueError as e:
                    raise HTTPException(422, str(e))
        elif v < 0 or (k == "household_size" and not 1 <= v <= 50):
            raise HTTPException(422, f"{k} out of range")
        settings.put(db, k, v)
    db.commit()
    return _full_status(db)


# ---------- history ----------
@r.get("/history")
def history(limit: int = 60, item_id: Optional[int] = None, db=Depends(get_db), u=Depends(owner_only)):
    q = (select(Movement, Item.name, Item.unit, User.name)
         .join(Item, Item.id == Movement.item_id).join(User, User.id == Movement.user_id)
         .order_by(Movement.id.desc()).limit(max(1, min(limit, 200))))
    if item_id:
        q = q.where(Movement.item_id == item_id)
    return [{"ts": m.ts.isoformat(), "item": iname, "unit": unit, "delta": m.delta, "reason": m.reason, "by": uname,
             "unit_price": m.unit_price, "photo_url": photo_url(db, m.photo_id)} for m, iname, unit, uname in db.execute(q)]


# ---------- meals & guests ----------
class MealEntry(BaseModel):
    on_date: date
    meal: str = "dinner"
    recipe_id: int
    servings: int = 2


class MealsIn(BaseModel):
    entries: list[MealEntry]


class RangeIn(BaseModel):
    start: Optional[date] = None
    days: int = 7


def _meal_out(m: MealPlan, names):
    return {"id": m.id, "date": m.on_date.isoformat(), "meal": m.meal, "recipe_id": m.recipe_id,
            "name": names.get(m.recipe_id, "?"), "servings": m.servings}


@r.get("/meals")
def meals_list(start: Optional[date] = None, days: int = 7, db=Depends(get_db), u=Depends(current_user)):
    names = {x.id: x.name for x in db.scalars(select(Recipe))}
    return [_meal_out(m, names) for m in meals.saved(db, start or date.today(), max(1, min(days, 31)))]


@r.post("/meals/suggest")
def meals_suggest(b: RangeIn = RangeIn(), db=Depends(get_db), u=Depends(owner_only)):
    return meals.suggest(db, b.start or date.today(), max(1, min(b.days, 14)))


@r.put("/meals")
def meals_save(b: MealsIn, db=Depends(get_db), u=Depends(owner_only)):
    for e in b.entries:
        if e.meal not in ("breakfast", "lunch", "dinner") or not 1 <= e.servings <= 50 or not db.get(Recipe, e.recipe_id):
            raise HTTPException(422, "bad meal entry")
        row = db.scalar(select(MealPlan).where(MealPlan.on_date == e.on_date, MealPlan.meal == e.meal))
        if row:
            row.recipe_id, row.servings = e.recipe_id, e.servings
        else:
            db.add(MealPlan(on_date=e.on_date, meal=e.meal, recipe_id=e.recipe_id, servings=e.servings))
    db.commit()
    return {"saved": len(b.entries)}


@r.delete("/meals/{id}")
def meals_delete(id: int, db=Depends(get_db), u=Depends(owner_only)):
    m = db.get(MealPlan, id)
    if not m:
        raise HTTPException(404, "not found")
    db.delete(m)
    db.commit()
    return {"ok": True}


@r.post("/meals/to-order")
def meals_to_order(b: RangeIn = RangeIn(), db=Depends(get_db), u=Depends(owner_only)):
    entries = meals.saved(db, b.start or date.today(), max(1, min(b.days, 31)))
    if not entries:
        raise HTTPException(422, "no saved meals in that range")
    lines = meals.shortfall_lines(db, meals.plan_for_entries(db, entries))
    if lines:
        reorder.merge_lines(db, lines)
    db.commit()
    return {"added": len(lines), "lines": lines}


class GuestsIn(BaseModel):
    people: int
    recipe_ids: list[int]
    add_to_order: bool = False


@r.post("/guests")
def guests(b: GuestsIn, db=Depends(get_db), u=Depends(owner_only)):
    if not 1 <= b.people <= 500 or not b.recipe_ids:
        raise HTTPException(422, "people 1-500 and at least one recipe")
    try:
        plan = prep.plan(db, [{"recipe_id": i, "servings": b.people} for i in b.recipe_ids])
    except ValueError as e:
        raise HTTPException(422, str(e))
    lines = meals.shortfall_lines(db, plan, "guests")
    if b.add_to_order and lines:
        reorder.merge_lines(db, lines)
    db.commit()
    return {"plan": plan, "added": len(lines) if b.add_to_order else 0}
