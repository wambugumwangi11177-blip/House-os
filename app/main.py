import asyncio
import os
import hmac
import time
from contextlib import asynccontextmanager
from datetime import date
from threading import Lock
from typing import Annotated, Optional, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.exception_handlers import request_validation_exception_handler
from pydantic import BaseModel, Field, ConfigDict, FiniteFloat
from sqlalchemy import select, text

from app.cookbook import router as cookbook_router,readable
from app.utilities import router as utility_router
from app.routes_plus import r as plus_router
from app.routes_tools import r as tools_router, check_order
from app.routes_work import r as work_router
from app import households
from app.models import Setting
from app.auth import original_db, current_user, get_db, hash_pin, owner_only, session_for
from app.db import Base, SessionLocal, engine, now
from app.models import Audit, Boda, Dispatch, Draft, Item, Photo, Recipe, User
from app.seed import seed
from app.routes_home import r as home_router
from app.routes_ops import r as ops_router
from execution import appliances, batches, bills, budget, chores, delivery, dispatch, expiry, inventory, notify, prep, reorder, settings, usage, validator
from orchestration import ask as ask_flow


@asynccontextmanager
async def lifespan(_):
    Base.metadata.create_all(engine)
    households.initialize()
    with SessionLocal() as s:
        seed(s)
        s.commit()
    if os.getenv("HOUSE_JOBS") != "1":
        yield
        return
    from orchestration.scheduler import run
    if os.getenv("HOUSE_AI_SAMPLES")=="1" and os.getenv("OPENROUTER_API_KEY"):
        from app.cookbook import sample_ideas
        from threading import Thread
        Thread(target=sample_ideas,daemon=True).start()
    worker = asyncio.create_task(run())
    try:
        yield
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)


app = FastAPI(title="House OS", lifespan=lifespan)
api = APIRouter(prefix="/api")


@app.exception_handler(RequestValidationError)
async def safe_validation(request, exc):
    # Never echo submitted credentials in a validation response.
    if request.url.path == "/api/login":
        return JSONResponse(status_code=422, content={"detail": "Check your sign-in details. Enter your 12-character household code or leave it blank for the original home. Use a 4–12 digit PIN."})
    return await request_validation_exception_handler(request,exc)


@api.get("/health")
def health(db=Depends(original_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


# ---------- helpers ----------
def item_out(s, i: Item) -> dict:
    rate = usage.burn_rate(s, i.id)
    cover = usage.days_of_cover(i.qty, rate)
    return {"id": i.id, "name": i.name, "category": i.category, "unit": i.unit, "qty": i.qty,
            "par_level": i.par_level, "reorder_qty": i.reorder_qty, "lead_time_days": i.lead_time_days,
            "expiry_date": i.expiry_date.isoformat() if i.expiry_date else None, "location": i.location,
            "batches": [{"qty": b.qty, "expiry_date": b.expiry_date.isoformat()} for b in batches.for_item(s, i.id)],
            "burn_per_day": round(rate, 3), "days_left": None if cover is None else round(cover, 1),
            "low": bool(i.par_level > 0 and i.qty <= i.par_level)}


def draft_out(d: Draft, db=None) -> dict:
    out = {"id": d.id, "kind": d.kind, "status": d.status, "source": d.source, "payload": d.payload,
           "created_at": d.created_at.isoformat()}
    if d.kind == "order":
        disp = delivery.ADAPTER.dispatch(d.payload, shared=not (db and db.info.get("home")))
        out["text"] = disp["text"]
        if d.status == "approved":
            out["links"] = disp["links"]
        if db is not None:
            est, unpriced = budget.estimate_lines(db, d.payload.get("lines", []))
            fd = settings.get_float(db, "free_delivery_min", 600.0)
            out["est_total"], out["unpriced"] = est, unpriced
            out["free_delivery_gap"] = 0 if est >= fd else (round(fd - est, 2) if unpriced == 0 and est > 0 else None)
            out["fulfilment"], out["fulfil_status"] = d.fulfilment, d.fulfil_status
            rows = db.execute(select(Dispatch, Boda.name, Boda.phone).join(Boda, Boda.id == Dispatch.boda_id)
                              .where(Dispatch.draft_id == d.id, Dispatch.attempt == d.attempt).order_by(Dispatch.id)).all()
            out["dispatches"] = [{"boda": n, "status": x.status} for x, n, _ in rows]
            acc = next(((n, ph) for x, n, ph in rows if x.status == "accepted"), None)
            out["boda"] = {"name": acc[0], "phone": acc[1]} if acc else None
    return out


def _open_draft(db, id: int) -> Draft:
    d = db.get(Draft, id, with_for_update=True)
    if not d or d.status != "draft":
        raise HTTPException(404, "no open draft with that id")
    return d


# ---------- auth ----------
class Login(BaseModel):
    name: str
    pin: str = Field(max_length=64)
    household: str = Field(default="", max_length=20)


_login_lock = Lock()
_FAILS = {}


def check_attempt(code, role, valid):
    key = (code, role)
    with _login_lock:
        current = time.monotonic()
        recent = [ts for ts in _FAILS.get(key, []) if current - ts < 300]
        if len(recent) >= 5:
            raise HTTPException(429, "Too many attempts. Try again in five minutes.")
        if not valid:
            _FAILS[key] = recent + [current]
            raise HTTPException(401, "Check your household code, role and PIN")
        _FAILS.pop(key, None)


@api.post("/login")
def login(b: Login):
    code = b.household.strip().upper()
    with households.open_home(code) as db:
        u = db.scalar(select(User).where(User.name == b.name)) if len(b.name) <= 50 else None
        check_attempt(code, u.name if u else "<unknown>", u and u.role!="disabled" and hmac.compare_digest(u.pin_hash, hash_pin(b.pin, code)))
        return session_for(u)


class Activation(BaseModel):
    code: str = Field(min_length=1, max_length=100)
    pin: str = Field(pattern=r"^[0-9]{6,12}$")


class Registration(Activation):
    label: str = Field(min_length=1, max_length=60)


@api.post("/households/invite")
def invite(db=Depends(get_db), u=Depends(owner_only)):
    return households.issue_invite(db)


@api.post("/households/register")
def register(body: Registration):
    code, recovery = households.register(body.code, body.label, body.pin)
    with households.open_home(code) as db:
        return session_for(db.scalar(select(User).where(User.role == "owner"))) | {"recovery": recovery}


class Recovery(Activation):
    household: str = Field(default="", max_length=12)


@api.post("/households/recover")
def recover(body: Recovery):
    import secrets
    code = body.household.upper()
    with households.open_home(code) as db:
        users = locked_users(db)
        row = db.get(Setting, "recovery_digest", with_for_update=True)
        if not row or not hmac.compare_digest(row.value, households.digest(body.code)):
            raise HTTPException(403, "Invalid recovery key")
        pin = hash_pin(body.pin, code)
        if db.scalar(select(User).where(User.pin_hash==pin)):
            raise HTTPException(422, "Choose a different PIN")
        users["owner"].pin_hash = pin
        replacement = secrets.token_urlsafe(24)
        row.value = households.digest(replacement)
        db.commit()
        with _login_lock:
            _FAILS.pop((code, "Owner"), None)
        return session_for(users["owner"]) | {"recovery": replacement}


def locked_users(db):
    return {row.role: row for row in db.scalars(select(User).order_by(User.id).with_for_update().execution_options(populate_existing=True))}


@api.post("/activate")
def activate(body: Activation, db=Depends(original_db)):
    import hashlib
    digest = hashlib.sha256(body.code.strip().encode()).hexdigest()
    if not hmac.compare_digest(digest, os.getenv("OWNER_SETUP_SHA256", "")):
        raise HTTPException(403, "Invalid setup code")
    owner = db.scalar(select(User).where(User.role == "owner").with_for_update())
    if not owner or settings.get(db, "owner_setup_used") == digest:
        raise HTTPException(409, "This code has already been used. Sign in with your PIN.")
    if db.scalar(select(User).where(User.pin_hash == hash_pin(body.pin))):
        raise HTTPException(422, "Choose a different PIN")
    owner.pin_hash = hash_pin(body.pin)
    settings.put(db, "owner_setup_used", digest)
    db.commit()
    with _login_lock:
        _FAILS.pop(("", owner.name), None)
    return session_for(owner)


class RecoveryRequest(BaseModel):
    current: str = Field(max_length=64)


@api.post("/households/recovery-key")
def recovery_key(body: RecoveryRequest, db=Depends(get_db), u=Depends(owner_only)):
    import secrets
    code = db.info.get("home", "")
    users = locked_users(db)
    check_attempt(code, "Owner", hmac.compare_digest(users["owner"].pin_hash, hash_pin(body.current, code)))
    key = secrets.token_urlsafe(24)
    settings.put(db, "recovery_digest", households.digest(key))
    db.commit()
    return {"recovery": key}


class PinChange(BaseModel):
    role: Literal["owner", "helper"]
    current: str = Field(max_length=64)
    pin: str = Field(pattern=r"^[0-9]{6,12}$")


@api.post("/access")
def change_pin(body: PinChange, db=Depends(get_db), u=Depends(owner_only)):
    code = db.info.get("home", "")
    users = locked_users(db)
    check_attempt(code, "Owner", hmac.compare_digest(users["owner"].pin_hash, hash_pin(body.current, code)))
    new_hash = hash_pin(body.pin, code)
    if db.scalar(select(User).where(User.pin_hash==new_hash)):
        raise HTTPException(422, "Choose a different PIN")
    target = users[body.role]
    target.pin_hash = new_hash
    db.commit()
    with _login_lock:
        _FAILS.pop((code, target.name), None)
    return session_for(users["owner"])




# ---------- items & movements ----------
Quantity = Annotated[FiniteFloat, Field(ge=0, le=1_000_000_000)]
Label = Annotated[str, Field(min_length=1, max_length=20)]


class ItemIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    category: Label = "food"
    unit: Label = "pcs"
    qty: Quantity = 0
    par_level: Quantity = 0
    reorder_qty: Quantity = 0
    lead_time_days: int = Field(default=1, ge=0, le=3650)
    expiry_date: Optional[date] = None
    location: str = Field(default="", max_length=50)


class ItemPatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    category: Optional[Label] = None
    unit: Optional[Label] = None
    par_level: Optional[Quantity] = None
    reorder_qty: Optional[Quantity] = None
    lead_time_days: Optional[int] = Field(default=None, ge=0, le=3650)
    location: Optional[str] = Field(default=None, max_length=50)


@api.get("/items")
def items(db=Depends(get_db), u=Depends(current_user)):
    return [item_out(db, i) for i in db.scalars(select(Item).order_by(Item.name))]


@api.get("/items/{item_id}/activity")
def stock_activity(item_id: int, db=Depends(get_db), u=Depends(owner_only)):
    from app.models import Movement

    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(404, "Item not found")
    rows = list(db.scalars(select(Movement).where(Movement.item_id == item_id)
                           .order_by(Movement.ts.desc(), Movement.id.desc()).limit(5001)))
    return {"item": item_out(db, item), "price": item.last_price,
            "rate": usage.burn_rate(db, item_id), "limited": len(rows) > 5000,
            "logs": [{"date": m.ts.isoformat() + "Z", "delta": m.delta,
                      "reason": m.reason, "price": m.unit_price} for m in rows[:5000]]}


@api.post("/items")
def add_item(b: ItemIn, db=Depends(get_db), u=Depends(owner_only)):
    if db.scalar(select(Item).where(Item.name == b.name.strip())):
        raise HTTPException(409, "item already exists")
    i = Item(**(b.model_dump() | {"name": b.name.strip(), "expiry_date": None}))
    db.add(i)
    db.flush()
    if b.expiry_date and b.qty > 0:
        batches.add(db, i, b.qty, b.expiry_date)
        batches.sync(db, i)
    db.commit()
    return item_out(db, i)


@api.patch("/items/{id}")
def patch_item(id: int, b: ItemPatch, db=Depends(get_db), u=Depends(owner_only)):
    i = db.get(Item, id)
    if not i:
        raise HTTPException(404, "item not found")
    for k, v in b.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(i, k, v)
    db.commit()
    return item_out(db, i)


class MoveIn(BaseModel):
    item_id: int
    qty: FiniteFloat = Field(ge=-1e9, le=1e9)
    reason: str
    expiry_date: Optional[date] = None
    unit_price: Optional[Quantity] = None
    photo_id: Optional[int] = None


@api.post("/movements")
def move(b: MoveIn, db=Depends(get_db), u=Depends(current_user)):
    if b.photo_id and not db.get(Photo, b.photo_id):
        raise HTTPException(422, "photo not found")
    try:
        i = inventory.apply_movement(db, b.item_id, b.qty, b.reason, u.id, b.unit_price, b.photo_id, b.expiry_date)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return item_out(db, i)


@api.get("/dashboard")
def dashboard(db=Depends(get_db), u=Depends(current_user)):
    out = {"low": [item_out(db, i) for i in db.scalars(select(Item)) if i.par_level > 0 and i.qty <= i.par_level],
           "expiring": expiry.expiring_batches(db),
           "can_cook": [r.name for r in prep.can_cook(db)],
           "appliance_alerts": appliances.alerts(db)}
    today = chores.today_list(db)
    out["chores"] = {"due": len(today), "done": sum(1 for c in today if c["done"])}
    if u.role == "owner":
        out["bills_due"] = [{"name": b.name, "amount": b.amount, "next_due": b.next_due.isoformat(),
                             "overdue": b.next_due < date.today()} for b in bills.due_soon(db)]
        out["budget"] = budget.status(db)
    return out


# ---------- drafts (orders & recipes) ----------
@api.get("/drafts")
def drafts(db=Depends(get_db), u=Depends(current_user)):
    rows = db.scalars(select(Draft).where(Draft.status.in_(["draft", "approved"])).order_by(Draft.id.desc())).all()
    if u.role != "owner":  # helper only needs approved orders to receive
        rows = [d for d in rows if d.kind == "order" and d.status == "approved"]
    return [draft_out(d, db) for d in rows]


@api.post("/drafts/refresh")
def refresh(db=Depends(get_db), u=Depends(owner_only)):
    d = reorder.upsert_order_draft(db)
    db.commit()
    return draft_out(d, db) if d else None


class OrderLine(BaseModel):
    item_id: int
    qty: FiniteFloat = Field(ge=0.0001, le=1e9)


class DraftEdit(BaseModel):
    lines: list[OrderLine] = Field(min_length=1)  # [{"item_id": 1, "qty": 3}] - omitted lines are removed


@api.patch("/drafts/{id}")
def edit_draft(id: int, b: DraftEdit, db=Depends(get_db), u=Depends(owner_only)):
    d = _open_draft(db, id)
    if d.kind != "order":
        raise HTTPException(422, "only order drafts are editable")
    want = {line.item_id: line.qty for line in b.lines}
    if len(want) != len(b.lines) or set(want) - {line["item_id"] for line in d.payload["lines"]}:
        raise HTTPException(422, "each item must appear once and belong to this order")
    d.payload = {**d.payload, "lines": [{**l, "qty": want[l["item_id"]]} for l in d.payload["lines"] if l["item_id"] in want]}
    db.commit()
    return draft_out(d, db)


class BasketItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=20)
    qty: FiniteFloat = Field(ge=0.0001, le=100000)
    brand: str = Field(default="", max_length=70)


class Basket(BaseModel):
    lines: list[BasketItem] = Field(min_length=1, max_length=100)
    draft_id: int | None = None
    original: dict | None = None
    shop: str = Field(default="", max_length=70)
    stops: str = Field(default="", max_length=200)
    remember: bool = False
    fare: FiniteFloat | None = Field(default=None, ge=0, le=100000)
    method: Literal["cash", "mpesa"] = "cash"


@api.get("/shopping")
def preferences(db=Depends(get_db), u=Depends(owner_only)):
    saved = {k: v for k, v in db.execute(select(Setting.key, Setting.value).where(
        Setting.key.startswith("pick:")))}
    past = db.scalars(select(Draft).where(Draft.kind == "order", Draft.status == "received")
                      .order_by(Draft.id.desc()).limit(30))
    return {"saved": saved, "past": [{"id": d.id, "text": delivery.shopping_text(d.payload)}
                                    for d in past]}


@api.post("/shopping")
def save_basket(b: Basket, db=Depends(get_db), u=Depends(owner_only)):
    db.scalar(select(User).where(User.id == u.id).with_for_update())
    d = db.scalar(select(Draft).where(Draft.status == "draft", Draft.kind == "order")
                  .order_by(Draft.id.desc()).with_for_update())
    if (d.id if d else None) != b.draft_id or (d and d.payload != b.original):
        raise HTTPException(409, "The list changed. Reopen Orders before editing.")
    if not d:
        d = Draft(kind="order")
        db.add(d)
    catalog = {i.name.casefold(): i for i in db.scalars(select(Item))}
    lines, seen = [], set()
    for row in b.lines:
        key = row.name.casefold()
        if key in seen:
            raise HTTPException(422, "Combine duplicate items into one quantity.")
        seen.add(key)
        item = catalog.get(key)
        if not item:
            item = Item(name=row.name, unit=row.unit, category="other")
            db.add(item)
            db.flush()
        if item.unit != row.unit:
            raise HTTPException(422, f"Use {item.unit} for {item.name}")
        lines.append(dict(item_id=item.id, name=item.name, unit=item.unit, qty=row.qty,
                          brand=row.brand, reason="Selected by household", source="user"))
        if b.remember:
            settings.put(db, f"pick:{item.id}", row.brand)
    if b.remember:
        settings.put(db, "pick:shop", b.shop)
    d.source = "user"
    d.payload = dict(lines=lines, shop=b.shop, stops=b.stops, fare=b.fare, method=b.method)
    db.commit()
    return {"id": d.id}


class ApproveIn(BaseModel):
    original: dict | None = None
    fulfilment: Optional[str] = None  # "self" | "boda"; order drafts only


@api.post("/drafts/{id}/approve")
def approve(id: int, b: ApproveIn = ApproveIn(), db=Depends(get_db), u=Depends(owner_only)):
    d = _open_draft(db, id)
    mode = None
    if d.kind == "order":
        if b.original is not None and d.payload != b.original:
            raise HTTPException(409, "List changed. Review again.")
        check_order(db,d)
        mode = b.fulfilment or settings.get(db, "default_fulfilment", "self")
        if mode not in ("self", "boda"):
            raise HTTPException(422, "fulfilment must be self or boda")
        if mode == "boda":
            problem = dispatch.ready(db)
            if problem:
                raise HTTPException(422, problem)
    if d.kind == "recipe":
        p = d.payload
        if db.scalar(select(Recipe).where(Recipe.name == p["name"])):
            raise HTTPException(409, "a recipe with that name exists")
        db.add(Recipe(name=p["name"], servings=p["servings"], ingredients=p["ingredients"]))
    d.status, d.decided_by, d.decided_at = "approved", u.id, now()
    db.add(Audit(actor=u.name, action="approve", detail={"draft": d.id, "kind": d.kind, "fulfilment": mode}))
    if d.kind == "order":
        d.fulfilment = mode
        if mode == "boda":
            dispatch.start(db, d)
        else:
            d.fulfil_status = "self"
        notify.notify(db, ("helper",), "Order approved",
                      "A boda is being called." if mode == "boda" else "Owner is shopping, or collecting it, themselves.")
    db.commit()
    return draft_out(d, db)


@api.post("/drafts/{id}/reject")
def reject(id: int, db=Depends(get_db), u=Depends(owner_only)):
    d = _open_draft(db, id)
    d.status, d.decided_by, d.decided_at = "rejected", u.id, now()
    db.commit()
    return draft_out(d, db)


class Receive(BaseModel):
    received: dict[str, Quantity] = {}  # optional per-item override {"item_id": qty}
    prices: dict[str, Quantity] = {}  # optional {"item_id": unit price in KES}
    expiries: dict[str, date] = {}  # optional {"item_id": expiry date} -> creates an expiry batch


@api.post("/drafts/{id}/receive")
def receive(id: int, b: Receive = Receive(), db=Depends(get_db), u=Depends(current_user)):
    d = db.get(Draft, id, with_for_update=True)
    if not d or d.kind != "order" or d.status != "approved":
        raise HTTPException(404, "no approved order with that id")
    ordered = {str(line["item_id"]): line["qty"] for line in d.payload["lines"]}
    if (set(b.received) | set(b.prices) | set(b.expiries)) - ordered.keys():
        raise HTTPException(422, "unknown order item")
    if any(q > ordered[k] for k, q in b.received.items()):
        raise HTTPException(422, "received quantity exceeds approval")
    if not any(b.received.get(k, q) for k, q in ordered.items()):
        raise HTTPException(422, "no items received")
    try:
        for l in sorted(d.payload["lines"], key=lambda line: line["item_id"]):
            q = b.received.get(str(l["item_id"]), l["qty"])
            if q > 0:
                inventory.apply_movement(db, l["item_id"], q, "restock", u.id, unit_price=b.prices.get(str(l["item_id"])),
                                         expiry_date=b.expiries.get(str(l["item_id"])))
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e))
    db.add(Audit(actor=u.name,action="received",detail={"title":f"Order #{id}"}))
    d.status = "received"
    notify.notify(db, ("owner",), "Order received", f"Order #{d.id} was received and stock is updated.")
    db.commit()
    return draft_out(d, db)


# ---------- recipes & prep ----------
class RecipeIn(BaseModel):
    name: str
    servings: int = 2
    ingredients: list[dict]  # [{"item": "rice", "qty": 0.4}]


@api.get("/recipes")
def recipes(db=Depends(get_db), u=Depends(current_user)):
    return list(readable(db))

@api.get("/recipes/can-cook")
def can_cook(db=Depends(get_db), u=Depends(current_user)):
    return [{"id": r.id, "name": r.name} for r in prep.can_cook(db)]


@api.post("/recipes")
def add_recipe(b: RecipeIn, db=Depends(get_db), u=Depends(owner_only)):
    try:
        v = validator.validate(db, {"type": "add_recipe", **b.model_dump()})
    except (validator.Rejected, ValueError) as e:
        raise HTTPException(422, str(e))
    if db.scalar(select(Recipe).where(Recipe.name == v["name"])):
        raise HTTPException(409, "a recipe with that name exists")
    r = Recipe(name=v["name"], servings=v["servings"], ingredients=v["ingredients"])
    db.add(r)
    db.commit()
    return {"id": r.id, "name": r.name}


class PrepIn(BaseModel):
    picks: list[dict]  # [{"recipe_id": 1, "servings": 4}]


@api.post("/prep")
def prep_plan(b: PrepIn, db=Depends(get_db), u=Depends(current_user)):
    try:
        return prep.plan(db, b.picks)
    except ValueError as e:
        raise HTTPException(422, str(e))


# ---------- ask dashboard ----------
class AskIn(BaseModel):
    cloud: bool = False
    question: str


@api.post("/ask")
def ask(b: AskIn, db=Depends(get_db), u=Depends(owner_only)):
    out = ask_flow.handle(db, b.question[:500], b.cloud)
    db.commit()
    return out


@api.post("/demo")
def sample_home():
    from app.demo import start
    return start()

app.include_router(cookbook_router)
app.include_router(utility_router)
app.include_router(plus_router)
app.include_router(api)
app.include_router(work_router)
app.include_router(tools_router)
app.include_router(home_router)
app.include_router(ops_router)
app.mount("/", StaticFiles(directory="frontend", html=True), name="web")
