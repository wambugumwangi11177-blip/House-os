"""Short-lived, process-local sample homes. No registry entries or production exports."""

from collections import OrderedDict
from datetime import date, timedelta
from threading import Lock
from tempfile import TemporaryDirectory
from time import monotonic
from secrets import token_hex
from shutil import copyfile
from pathlib import Path
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.db import Base, now
from app.models import (
    Method,
    UtilityEvent,
    User,
    Item,
    Movement,
    Recipe,
    MealPlan,
    Chore,
    ChoreLog,
    Appliance,
    Bill,
    BillPayment,
    Audit,
    Entry,
)
from execution import settings, reorder, batches

_lock = Lock()
_sessions = OrderedDict()
_root = TemporaryDirectory(prefix="house-samples-")


def _engine(path):
    eng = create_engine(
        "sqlite:///" + str(path), connect_args={"check_same_thread": False}
    )

    @event.listens_for(eng, "connect")
    def limit(conn, _):
        conn.execute("PRAGMA max_page_count=2048")

    return eng


def open_demo(code):
    with _lock:
        if code not in _sessions or monotonic() - _sessions[code][0] > 3600:
            raise HTTPException(401, "Demo ended. Reload for a new sample.")
        _, eng, _path = _sessions[code]
        return Session(
            eng,
            expire_on_commit=False,
            info=dict(home=code, label="Acacia House · Nairobi", demo=True),
        )


def start():
    from app.auth import session_for

    with _lock:
        root = Path(_root.name)
        source = root / (str(date.today()) + ".db")
        if not source.exists():
            eng = _engine(source)
            try:
                Base.metadata.create_all(eng)
                with Session(eng) as db:
                    populate(db)
                    db.commit()
            except Exception:
                source.unlink(missing_ok=True)
                raise
            finally:
                eng.dispose()
        while _sessions and (
            len(_sessions) >= 32
            or monotonic() - next(iter(_sessions.values()))[0] > 3600
        ):
            _, (_, old, path) = _sessions.popitem(last=False)
            old.dispose()
            path.unlink(missing_ok=True)
        code = "demo-" + token_hex(16)
        target = root / (code + ".db")
        copyfile(source, target)
        _sessions[code] = (monotonic(), _engine(target), target)
    with open_demo(code) as db:
        return {u.role: session_for(u) for u in db.query(User).all()}


def populate(db):
    def day(n):
        return date.today() + timedelta(days=n)

    for i, (name, role) in enumerate(
        [
            ("Amani", "owner"),
            ("Joy", "helper"),
            ("Kamau", "driver"),
            ("Nia", "chef"),
            ("Wanjiku", "manager"),
            ("Asha", "nanny"),
            ("Ali", "gardener"),
            ("Imani", "family"),
            ("Sam", "keeper"),
            ("Toni", "contractor"),
            ("Jay", "guest"),
        ],
        1,
    ):
        db.add(User(id=i, name=name, role=role, pin_hash=token_hex(32)))
    db.flush()
    settings.put(db, "weekly_budget", 9500)
    settings.put(db, "household_size", 5)
    for name, unit, qty, rate, price, room, life in [
        ("Milk", "L", 1, 1.5, 110, "Kitchen", 1),
        ("Eggs", "pcs", 8, 4, 20, "Kitchen", 9),
        ("Rice", "kg", 6, 0.45, 220, "Pantry", 0),
        ("Tomatoes", "kg", 1, 0.3, 140, "Kitchen", 2),
        ("Chicken", "kg", 3, 0.4, 650, "Freezer", 25),
        ("Flour", "kg", 4, 0.3, 100, "Pantry", 0),
        ("Cooking oil", "L", 0.3, 0.15, 320, "Pantry", 0),
        ("Maize flour", "kg", 4, 0.28, 112, "Pantry", 0),
        ("Sukuma wiki", "kg", 1.3, 0.18, 90, "Kitchen", 3),
        ("Dish soap", "L", 0.18, 0.045, 260, "Sink", 0),
        ("Hand wash", "L", 0.7, 0.035, 450, "Bathroom", 0),
        ("Laundry liquid", "L", 2, 0.09, 380, "Laundry", 0),
    ]:
        it = Item(
            name=name,
            unit=unit,
            qty=qty,
            par_level=rate * 2,
            reorder_qty=rate * 5,
            location=room,
            last_price=price,
            category="soap" if room in ("Laundry", "Bathroom", "Sink") else "food",
            expiry_date=day(life) if life else None,
        )
        db.add(it)
        db.flush()
        if life:
            batches.add(db, it, qty, day(life))

        def demand(n):
            factor = (0.8, 1.1, 0.95, 1.25, 0.75, 1.15, 1.0)[(n + it.id) % 7]
            if 18 <= n <= 20:
                factor *= 1.5
            if 40 <= n <= 44:
                factor *= 0.45
            if room == "Laundry":
                factor = 3.5 if day(-n).weekday() in (2, 5) else 0
            return round(rate * factor, 3) if unit != "pcs" else round(rate * factor)

        for n in range(89, -1, -1):
            ts = now() - timedelta(days=n)
            if n % 5 == 4:
                p = 90 if name == "Milk" and n > 4 else price
                db.add(
                    Movement(
                        item_id=it.id,
                        delta=sum(demand(n - k) for k in range(5)),
                        unit_price=p,
                        ts=ts - timedelta(minutes=10),
                        reason="restock",
                        user_id=2,
                    )
                )
            if demand(n):
                db.add(
                    Movement(
                        item_id=it.id,
                        delta=-demand(n),
                        ts=ts,
                        reason="waste"
                        if name == "Tomatoes" and n in (2, 16, 46)
                        else "use",
                        user_id=2,
                    )
                )
    for i, (name, ingredients) in enumerate(
        [
            (
                "Chicken pilau",
                {"chicken": 0.8, "rice": 0.45, "tomatoes": 0.25, "cooking oil": 0.04},
            ),
            ("Tomato omelette", {"eggs": 5, "tomatoes": 0.2, "cooking oil": 0.03}),
            ("Pancakes", {"eggs": 2, "flour": 0.4, "milk": 0.5}),
        ],
        1,
    ):
        db.add(
            Recipe(
                id=i,
                name=name,
                servings=5,
                ingredients=[dict(item=k, qty=v) for k, v in ingredients.items()],
            )
        )
    db.flush()
    db.add(
        Recipe(
            id=4,
            name="Our Sunday ugali",
            servings=5,
            ingredients=[{"item": "maize flour", "qty": 0.55}],
        )
    )
    db.flush()
    for id, steps, cue, extras, minutes in [
        (
            1,
            "Brown the spiced chicken and tomatoes.\nAdd rice and water. Simmer covered until cooked.\nRest before serving.",
            "Separate grains, with no excess liquid.",
            "Water, pilau masala, onions and salt",
            45,
        ),
        (
            2,
            "Soften diced tomatoes in oil.\nAdd beaten eggs and cook until set.",
            "Set centre, soft edges.",
            "Salt and coriander",
            12,
        ),
        (
            3,
            "Whisk the eggs with milk.\nFold in the flour and rest the batter.\nCook thin rounds on both sides.",
            "Light and flexible.",
            "A little oil for the pan",
            25,
        ),
        (
            4,
            "Bring the water to a boil in our heavy sufuria.\nSprinkle in a handful of flour and stir until smooth.\nFold in the rest in stages with the mwiko.\nLower the heat, cover briefly, then fold and turn out.",
            "Firm enough to hold its shape, still soft enough to pinch. Keep a little hot water aside.",
            "1.2 L water",
            20,
        ),
    ]:
        db.add(
            Method(
                recipe_id=id,
                steps=steps,
                cue=cue,
                extras=extras,
                minutes=minutes,
                author=4,
            )
        )
    for i in range(7):
        for meal, rid in [("breakfast", 2 + i % 2), ("dinner", [1, 4, 2][i % 3])]:
            db.add(MealPlan(on_date=day(i), meal=meal, recipe_id=rid, servings=5))
    for i, name in enumerate(
        ["Water balcony plants", "Change guest linen", "Clean kitchen"], 1
    ):
        db.add(Chore(id=i, name=name))
        db.flush()
        for n in range(0 if i == 1 else 1, 90):
            db.add(ChoreLog(chore_id=i, on_date=day(-n), user_id=2))
    for i, (name, cost, due) in enumerate(
        [("Fibre", 4200, 1), ("Water", 2350, 4), ("Estate service", 8500, 15)], 1
    ):
        db.add(
            Bill(id=i, name=name, amount=cost, next_due=day(due), due_day=day(due).day)
        )
        db.flush()
        for n in [30, 60, 90]:
            db.add(BillPayment(bill_id=i, amount=cost, paid_on=day(due - n), user_id=1))
    db.add(
        Appliance(
            name="Washing machine",
            location="Laundry",
            service_interval_days=180,
            last_service=day(-178),
            warranty_until=day(95),
        )
    )

    def record(k, title, n=0, state="active", actor=1, **data):
        db.add(
            Entry(
                kind=k,
                title=title,
                due=day(n),
                state=state,
                actor_id=actor,
                assignee=data.get("staff"),
                data=data,
            )
        )

    record("tasks", "Prepare guest suite", 1, "open", place="Guest suite", staff=2)
    record("shifts", "Morning shift", 0, "open", staff=2, start="07:00", end="15:00")
    record(
        "handover", "Fresh linen in cupboard", 0, "open", 2, staff=1, place="Laundry"
    )
    record(
        "claims",
        "Market transport",
        0,
        "pending",
        2,
        amount=450,
        category="Transport",
        ref="SIM-12",
    )
    record("leave", "Family visit", 8, "pending", 3, until=str(day(10)))
    record(
        "payroll", "Weekend cover", 2, "pending", staff=4, hours=10, rate=350, extra=250
    )
    record(
        "advances",
        "Petty cash",
        1,
        "open",
        staff=2,
        amount=3000,
        spent=2400,
        returned=350,
    )
    record("limits", "Groceries", amount=32000)
    record("subscriptions", "Music", 5, amount=500)
    record(
        "vendors", "Green Basket", 10, contact="Sample vendor", deliveries=20, late=1
    )
    for v, p in [("Green Basket", 980), ("Market stall", 1050)]:
        record(
            "prices",
            "Rice",
            vendor=v,
            unit="kg",
            quantity=5,
            amount=p,
            delivery=80,
            loss=1,
        )
    from app.utilities import local_now

    stamp = local_now().replace(second=0, microsecond=0) - timedelta(minutes=10)
    power = 17.6
    water = 134.7
    for n in range(90):
        t = stamp - timedelta(days=n)
        db.add(
            UtilityEvent(
                service="water", kind="reading", at=t, units=round(water, 3), actor=1
            )
        )
        db.add(
            UtilityEvent(
                service="electricity",
                kind="balance",
                at=t,
                units=round(power, 2),
                actor=1,
            )
        )
        use = [6.8, 7.1, 6.3, 8.6, 9.1, 7.4, 6.9][n % 7]
        power += use
        water -= 0.91 if n == 0 else [0.54, 0.47, 0.5, 0.61, 0.45, 0.52, 0.46][n % 7]
        if power > 85 and n < 89:
            power -= 75
            db.add(
                UtilityEvent(
                    service="electricity",
                    kind="load",
                    at=t - timedelta(hours=3),
                    units=75,
                    amount=2025,
                    actor=1,
                )
            )
    for n in [26, 56, 86]:
        db.add(
            UtilityEvent(
                service="water",
                kind="payment",
                at=stamp - timedelta(days=n),
                amount=2350,
                actor=1,
                bill_id=2,
            )
        )
    for person, title, place in [
        (3, "Collect visiting family", "Station"),
        (4, "Prepare dinner for five", "Kitchen"),
        (5, "Confirm guest checklist", "Guest suite"),
        (6, "Pack activity bags", "Playroom"),
        (7, "Check drip irrigation", "Garden"),
        (8, "Confirm Sunday lunch", "Dining room"),
        (9, "Check soap dispensers", "Bathroom"),
        (10, "Inspect cupboard hinge", "Kitchen"),
    ]:
        record("tasks", title, 0, "open", staff=person, place=place)
    record("vehicles", "Family car", -1, km=235, fuel=20, amount=3600, next=str(day(9)))
    record("assets", "Fridge", 12, place="Kitchen", amount=85000, serial="SIM-A")
    record(
        "maintenance",
        "Service washer",
        2,
        "open",
        place="Laundry",
        vendor="Demo repairs",
        amount=4500,
        replace=65000,
    )
    record(
        "calendar",
        "Sunday lunch",
        (6 - day(0).weekday()) % 7,
        place="Garden",
        start="13:00",
    )
    record(
        "guests",
        "Cousins visiting",
        1,
        people=3,
        until=str(day(3)),
        place="Guest suite",
    )
    record(
        "contacts",
        "Estate desk",
        30,
        contact="Demo only",
        place="Reception",
        category="Building",
    )
    record("documents", "Home insurance", 7, category="Policy", ref="SIM-90")
    from app.models import Audit

    for ago in [3, 10, 17, 24, 31, 38]:
        db.add(
            Audit(
                action="meal logged",
                actor="Nia",
                ts=now() - timedelta(days=ago),
                detail={"title": "Our Sunday ugali", "servings": 5},
            )
        )
    record("memory", "Prefer firm ugali", 30, category="Food", source="Amani")
    record("memory", "Prefer local produce", 30, category="Shopping", source="Amani")
    record("manual", "Keep spare towels in the left cupboard", 30, place="Guest suite")
    record("properties", "Acacia House", 30, place="Nairobi", contact="Amani")
    record("messages", "Confirm guest arrival", 1, "open", staff=2)
    record("requests", "Extra chairs", 1, "pending", 2, amount=600)
    record(
        "incidents",
        "Loose cupboard handle",
        1,
        "open",
        2,
        place="Kitchen",
        priority="Routine",
    )
    record("counts", "Eggs", 0, "open", expected=8, actual=7)
    record(
        "nutrition",
        "Pancakes",
        portions=5,
        energy=1900,
        protein=65,
        allergens="Eggs, milk, wheat",
    )
    db.add(
        Audit(
            actor="Joy", action="submitted claim", detail={"title": "Market transport"}
        )
    )
    reorder.upsert_order_draft(db)
