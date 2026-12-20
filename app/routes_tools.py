import base64
import io
import re
import subprocess
from datetime import date, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, FiniteFloat
from sqlalchemy import select
from app.auth import current_user, get_db, owner_only
from app.db import now
from app.models import Audit, Recipe, Item, Entry, User, Draft
from app.routes_work import once, audit
from execution import settings, budget, inventory, prep, insights

r = APIRouter(prefix="/api/tools")


@r.get("/report")
def report(
    days: int = Query(default=30, ge=1, le=365),
    db=Depends(get_db),
    u=Depends(owner_only),
):
    return insights.analyze(db, days)


class Policy(BaseModel):
    limit: FiniteFloat = Field(ge=0, le=100000000)
    budget_guard: bool
    require_prices: bool
    autonomy: Literal["Observe", "Recommend", "Prepare"]


def policy(db):
    return dict(
        limit=settings.get_float(db, "order_cap", 0),
        budget_guard=settings.get(db, "guard") == "1",
        require_prices=settings.get(db, "priced") == "1",
        autonomy=settings.get(db, "autonomy", "Prepare"),
    )


@r.get("/policy")
def get_policy(db=Depends(get_db), u=Depends(owner_only)):
    return policy(db)


@r.put("/policy")
def save_policy(b: Policy, db=Depends(get_db), u=Depends(owner_only)):
    for k, v in [
        ("order_cap", b.limit),
        ("guard", int(b.budget_guard)),
        ("priced", int(b.require_prices)),
        ("autonomy", b.autonomy),
    ]:
        settings.put(db, k, v)
    audit(db, u, "policy updated", title=b.autonomy)
    db.commit()
    return policy(db)


def check_order(db, draft):
    # Serialize concurrent owner approvals, then count pending commitments.
    db.scalar(select(User).where(User.role == "owner").with_for_update())
    rules = policy(db)
    estimate, missing = budget.estimate_lines(db, draft.payload["lines"])
    if missing and (rules["require_prices"] or rules["budget_guard"] or rules["limit"]):
        raise HTTPException(
            422, "A price is missing. Set reference prices in Stock before approving."
        )
    if rules["limit"] and estimate > rules["limit"]:
        raise HTTPException(422, "Estimated cost exceeds the order ceiling")
    if rules["budget_guard"]:
        status = budget.status(db)
        remaining = status["remaining"]
        if remaining is None:
            raise HTTPException(422, "Set a weekly grocery budget first")
        for d in db.scalars(
            select(Draft).where(Draft.kind == "order", Draft.status == "approved")
        ):
            amount, unknown = budget.estimate_lines(db, d.payload["lines"])
            if unknown:
                raise HTTPException(422, "An open order has unpriced items")
            remaining -= amount
        if estimate > remaining:
            raise HTTPException(422, "Estimate exceeds funds left after open orders")


class Reference(BaseModel):
    price: FiniteFloat | None = Field(default=None, gt=0, le=1000000)
    barcode: str = Field(default="", pattern="^[0-9]{0,18}$")
    room: str = Field(default="", max_length=50)


@r.put("/reference/{id}")
def reference(id: int, b: Reference, db=Depends(get_db), u=Depends(owner_only)):
    it = db.get(Item, id, with_for_update=True)
    if not it:
        raise HTTPException(404, "No stock item")
    if b.price is not None:
        it.last_price = b.price
    if b.room.strip():
        it.location = b.room.strip()
    if b.barcode:
        key = "barcode_" + b.barcode
        if settings.get(db, key) not in (None, str(id)):
            raise HTTPException(409, "Barcode is linked to another item")
        settings.put(db, key, id)
    audit(db, u, "reference updated", title=it.name)
    db.commit()
    return {"ok": True}


@r.get("/barcode/{code}")
def barcode(code: str, db=Depends(get_db), u=Depends(current_user)):
    return {"item": settings.get(db, "barcode_" + code)}


class PackEvent(BaseModel):
    action: Literal["opened", "checked", "finished"]
    size: FiniteFloat | None = Field(default=None, gt=0, le=1000000)
    key: str = Field(min_length=10, max_length=100)


@r.get("/packs/{item_id}")
def pack_status(item_id: int, db=Depends(get_db), u=Depends(current_user)):
    ident = settings.get(db, f"pack:{item_id}")
    opened = db.get(Audit, int(ident)) if ident else None
    return {"size": opened.detail["size"] if opened else None,
            "opened": opened.ts if opened else None,
            "last_days": settings.get_float(db, f"duration:{item_id}")}


@r.post("/packs/{item_id}")
def pack_event(item_id: int, b: PackEvent, db=Depends(get_db), u=Depends(current_user)):
    if u.role not in ("owner", "helper", "chef", "manager", "keeper"):
        raise HTTPException(403, "Stock access required")
    item = db.get(Item, item_id, with_for_update=True)
    if not item:
        raise HTTPException(404, "Item not found")
    once(db, u, "pack-" + b.key)
    key = f"pack:{item_id}"
    ident = settings.get(db, key)
    start = db.get(Audit, int(ident)) if ident else None
    if b.action == "opened":
        if start or not b.size or b.size > item.qty:
            raise HTTPException(409, "Check the package and available quantity")
        event = Audit(actor=u.name, action="opened", detail=dict(item=item.id, size=b.size, unit=item.unit))
        db.add(event)
        db.flush()
        settings.put(db, key, event.id)
    elif not start:
        raise HTTPException(409, "Record the opened package first")
    elif b.action == "finished":
        elapsed = round((now() - start.ts).total_seconds() / 86400, 2)
        settings.put(db, key, "")
        settings.put(db, f"duration:{item_id}", elapsed)
        audit(db, u, "finished", item=item.id, opened=start.id, days=elapsed)
    else:
        audit(db, u, "still using", item=item.id, opened=start.id)
    db.commit()
    return {"recorded": True}


class Cook(BaseModel):
    amounts: dict[str, FiniteFloat] | None = None
    recipe_id: int
    servings: int = Field(ge=1, le=500)
    yield_percent: FiniteFloat = Field(default=100, ge=1, le=100)
    key: str = Field(min_length=10, max_length=100)
    confirm: bool = False


@r.post("/cook")
def cook(b: Cook, db=Depends(get_db), u=Depends(current_user)):
    if not db.get(Recipe, b.recipe_id) or not db.get(Recipe, b.recipe_id).ingredients:
        raise HTTPException(404, "Recipe unavailable")
    if b.confirm:
        once(db, u, b.key)
        db.scalars(select(Item).order_by(Item.id).with_for_update()).all()
    plan = prep.plan(
        db, [{"recipe_id": b.recipe_id, "servings": b.servings * 100 / b.yield_percent}]
    )
    if b.amounts is not None:
        if set(b.amounts) != {x["item"] for x in plan["needs"]} or any(
            not .0001 <= value <= 100000 for value in b.amounts.values()
        ):
            raise HTTPException(422, "Check each ingredient and its units")
        for row in plan["needs"]:
            row["need"] = round(b.amounts[row["item"]], 4)
            row["short"] = round(max(0, row["need"] - row["have"]), 4)
        plan["missing"] = [x for x in plan["needs"] if x["short"] > 0]
    if b.confirm:
        if plan["missing"]:
            raise HTTPException(409, "Insufficient stock. Review the shortage.")
        items = {i.name.lower(): i for i in db.scalars(select(Item))}
        for line in plan["needs"]:
            it = items.get(line["item"])
            if (
                not it
                or it.category != "food"
                or it.expiry_date
                and it.expiry_date < date.today()
            ):
                raise HTTPException(422, "Resolve missing or expired stock first")
            try:
                inventory.apply_movement(db, it.id, line["need"], "use", u.id)
            except ValueError as exc:
                raise HTTPException(422, str(exc))
        audit(
            db,
            u,
            "meal logged",
            title=db.get(Recipe, b.recipe_id).name,
            servings=b.servings,
        )
        db.commit()
    return plan


class ReceiptLine(BaseModel):
    item_id: int
    qty: FiniteFloat = Field(gt=0, le=100000)
    price: FiniteFloat = Field(gt=0, le=1000000)
    expiry: date | None = None


class Receipt(BaseModel):
    key: str = Field(min_length=10, max_length=100)
    vendor: str = Field(min_length=1, max_length=100)
    ref: str = Field(min_length=1, max_length=80)
    total: FiniteFloat = Field(gt=0, le=1e9)
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)


@r.post("/receipt")
def receipt(b: Receipt, db=Depends(get_db), u=Depends(owner_only)):
    from decimal import Decimal

    if not b.ref.strip() or not b.vendor.strip():
        raise HTTPException(422, "Vendor and receipt number required")
    total = sum(Decimal(str(i.qty)) * Decimal(str(i.price)) for i in b.lines)
    if total.quantize(Decimal("0.01")) != Decimal(str(b.total)):
        raise HTTPException(422, "Line amounts do not match receipt total")
    once(db, u, b.key)
    once(
        db, u, "receipt:" + b.vendor.strip().casefold() + ":" + b.ref.strip().casefold()
    )
    for line in sorted(b.lines, key=lambda x: x.item_id):
        try:
            inventory.apply_movement(
                db,
                line.item_id,
                line.qty,
                "restock",
                u.id,
                unit_price=line.price,
                expiry_date=line.expiry,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    audit(db, u, "receipt recorded", title=b.vendor + " · " + b.ref, total=b.total)
    db.commit()
    return {"total": b.total}


class Scan(BaseModel):
    image: str = Field(max_length=2800000)


@r.post("/scan")
def scan(b: Scan, db=Depends(get_db), u=Depends(owner_only)):
    if db.info.get("demo"):
        raise HTTPException(403, "Use a private account to scan documents")
    try:
        from PIL import Image

        with Image.open(
            io.BytesIO(base64.b64decode(b.image.split(",", 1)[-1], validate=True)),
            formats=["JPEG", "PNG"],
        ) as img:
            if img.width * img.height > 5000000:
                raise ValueError
            buf = io.BytesIO()
            img.convert("L").save(buf, format="PNG")
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "6"],
            input=buf.getvalue(),
            capture_output=True,
            timeout=15,
            check=True,
        )
    except Exception:
        raise HTTPException(
            422,
            "Could not read this image. Use a clearer JPG or PNG, or enter the details.",
        )
    text = result.stdout.decode("utf-8", errors="replace")[:4500]
    items = list(db.scalars(select(Item)))
    rows = []
    for line in text.splitlines():
        matched = [
            i
            for i in items
            if re.search(r"(?<!\w)" + re.escape(i.name) + r"(?!\w)", line, re.I)
        ]
        nums = re.findall(r"\d+(?:\.\d+)?", line.replace(",", ""))
        if len(matched) == 1 and nums:
            rows.append({"id": matched[0].id, "amount": nums[-1]})
    return {"text": text, "suggestions": rows[:60]}


class Scenario(BaseModel):
    mode: Literal[
        "Normal",
        "Travel",
        "Guests",
        "Holiday",
        "Budget",
        "Emergency",
        "Employee absence",
        "Moving",
        "Event",
        "New baby",
        "Custom",
    ]
    start: date
    days: int = Field(ge=1, le=90)
    people: int = Field(ge=0, le=500)
    ceiling: FiniteFloat = Field(ge=0, le=1e9)
    recipe: int | None = None
    note: str = Field(default="", max_length=300)
    commit: bool = False
    key: str = Field(min_length=10, max_length=100)


@r.post("/scenario")
def scenario(b: Scenario, db=Depends(get_db), u=Depends(owner_only)):
    end = b.start + timedelta(days=b.days - 1)
    from app.models import Bill
    from execution import usage

    if b.recipe and (
        not b.people
        or not db.get(Recipe, b.recipe)
        or not db.get(Recipe, b.recipe).ingredients
    ):
        raise HTTPException(422, "Select a recipe and a positive headcount")
    required = {}
    if b.recipe:
        for line in prep.plan(db, [{"recipe_id": b.recipe, "servings": b.people}])[
            "needs"
        ]:
            required[line["item"]] = line["need"]
    coverage = []
    needs = []
    factor = b.people / (settings.get_float(db, "household_size", 1) or 1)
    for it in db.scalars(select(Item).order_by(Item.name)):
        if b.recipe:
            amount = required.get(it.name.lower(), 0)
        else:
            amount = usage.burn_rate(db, it.id) * factor * b.days
        if not amount:
            continue
        from execution import batches

        usable = it.qty - sum(
            x.qty for x in batches.for_item(db, it.id) if x.expiry_date < b.start
        )
        shortage = round(max(0, amount - usable), 3)
        coverage.append(
            dict(
                name=it.name,
                required=round(amount, 4),
                unit=it.unit,
                usable=round(usable, 4),
                shortage=shortage,
            )
        )
        if shortage:
            needs.append(
                dict(
                    item_id=it.id,
                    name=it.name,
                    qty=shortage,
                    unit=it.unit,
                    source="plan",
                    reason=b.mode,
                )
            )
    cost, unpriced = budget.estimate_lines(db, needs)
    due = [
        x.name
        for x in db.scalars(
            select(Bill).where(
                Bill.active.is_(True), Bill.next_due.between(b.start, end)
            )
        )
    ]
    checks = {
        "Travel": "Confirm staffing and pause unnecessary deliveries",
        "Guests": "Prepare rooms and confirm dietary needs",
        "Holiday": "Confirm supplier opening dates",
        "Budget": "Check nonessential renewals",
        "Emergency": "Review contacts and assign a coordinator",
        "Employee absence": "Assign cover and acknowledge handovers",
        "Moving": "Inventory each room before packing",
        "Event": "Confirm catering and seating",
        "New baby": "Review recurring supplies",
        "Normal": "Review stock and shifts",
        "Custom": "Confirm responsibilities",
    }
    tasks = [
        checks[b.mode],
        "Review shopping shortfalls" if needs else "Confirm available supplies",
    ]
    if due:
        tasks.append("Review due bills")
    if b.commit:
        once(db, u, b.key)
        db.add(
            Entry(
                kind="plans",
                actor_id=u.id,
                title=f"{b.mode} · {b.people} people",
                due=b.start,
                state="pending",
                data={
                    "mode": b.mode,
                    "people": b.people,
                    "amount": b.ceiling,
                    "until": end.isoformat(),
                    "note": b.note,
                    "checklist": tasks,
                    "lines": needs,
                },
            )
        )
        audit(db, u, "plan drafted", title=b.mode)
        db.commit()
    return dict(
        lines=needs,
        coverage=coverage,
        total=cost,
        unknown=unpriced,
        within=not unpriced and cost <= b.ceiling,
        tasks=tasks,
        bills=due,
        basis="Single meal"
        if b.recipe
        else "Observed 14-day rates scaled by headcount",
    )


class Command(BaseModel):
    phrase: str = Field(min_length=1, max_length=350)


@r.post("/interpret")
def interpret(b: Command, db=Depends(get_db), u=Depends(current_user)):
    phrase = b.phrase.casefold()
    for word, n in {
        "one": 1,
        "moja": 1,
        "two": 2,
        "mbili": 2,
        "mawili": 2,
        "three": 3,
        "tatu": 3,
        "four": 4,
        "nne": 4,
        "five": 5,
        "tano": 5,
        "six": 6,
        "sita": 6,
        "seven": 7,
        "saba": 7,
        "eight": 8,
        "nane": 8,
        "nine": 9,
        "tisa": 9,
        "ten": 10,
        "kumi": 10,
    }.items():
        phrase = re.sub(r"\b" + word + r"\b", str(n), phrase)
    numbers = re.findall(r"\b\d+(?:\.\d+)?\b", phrase)
    aliases = {
        "maziwa": "milk",
        "mayai": "eggs",
        "unga": "flour",
        "mchele": "rice",
        "sukari": "sugar",
        "mafuta": "cooking oil",
    }
    found = []
    for item in db.scalars(select(Item)):
        terms = [item.name.casefold()] + [
            k for k, v in aliases.items() if v == item.name.casefold()
        ]
        if any(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", phrase) for t in terms):
            found.append(item)
    if len(found) != 1 or len(numbers) != 1:
        raise HTTPException(
            422, "Say one item and one quantity at a time, in your stock unit."
        )
    return {
        "item": found[0].id,
        "quantity": float(numbers[0]),
        "unit": found[0].unit,
        "name": found[0].name,
    }
