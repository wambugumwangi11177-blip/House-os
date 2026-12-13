"""Read-only summaries. All predictions distinguish actuals, estimates and missing prices."""

from collections import defaultdict
from datetime import date, timedelta
from sqlalchemy import select
from app.db import now
from app.models import UtilityEvent, Entry, Item, Audit, Movement, BillPayment, Recipe
from execution import settings, bills, usage


def active_plan(db):
    key = settings.get(db, "active_plan")
    plan = db.get(Entry, int(key)) if key else None
    if (
        plan
        and plan.state == "approved"
        and plan.due <= date.today() <= date.fromisoformat(plan.data["until"])
    ):
        return plan


def analyze(db, days=30):
    today = date.today()
    since = now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=days - 1
    )
    first = today - timedelta(days=days - 1)
    entries = list(
        db.scalars(
            select(Entry).where(Entry.state != "archived").order_by(Entry.id.desc())
        )
    )
    paid = defaultdict(float)
    trend = defaultdict(float)
    limits = {}
    rooms = defaultdict(list)
    events = []
    agents = []
    quotes = {}
    estimates = defaultdict(float)
    timelines = []
    seen = set()
    for e in entries:
        d = e.data
        when = e.due or e.created.date()
        if e.kind in ("assets", "properties", "maintenance"):
            rooms[d["place"]].append(e.title)
        if e.kind == "utilities" and d["unit"] != "Watts":
            estimates[e.title + " · 30 days at current rate"] = round(
                30 * d["rate"] * d["quantity"] / d["hours"], 2
            )
        if e.kind == "memory" and when <= today:
            agents.append(["Review preference", e.title, "memory"])
        if e.kind == "subscriptions":
            estimates["Subscriptions"] += d["amount"]
        if e.kind == "limits" and when.strftime("%Y-%m") == today.strftime("%Y-%m"):
            limits.setdefault(e.title, d["amount"])
        if e.kind == "prices":
            from execution.modules import calculation

            group = (e.title.casefold(), d["unit"].casefold(), d["vendor"].casefold())
            if group not in seen:
                seen.add(group)
                key = e.title.casefold() + " / " + d["unit"].lower()
                quotes.setdefault(key, []).append(
                    {
                        "vendor": d["vendor"],
                        "cost": next(iter(calculation("prices", d).values())),
                        "date": when,
                    }
                )
        if e.kind == "claims" and e.state == "approved" and first <= when <= today:
            paid[d["category"]] += d["amount"]
            trend[str(when)] += d["amount"]
        if e.kind == "payroll" and e.state == "approved" and first <= when <= today:
            estimates["Approved gross pay in period"] += (
                d["hours"] * d["rate"] + d["extra"]
            )
        if e.kind == "counts" and e.state == "open" and d["actual"] != d["expected"]:
            agents.append(
                [
                    "Stock reconciliation",
                    f"{e.title} · counted {d['actual']:g}, expected {d['expected']:g}. Check unlogged movements.",
                    "counts",
                ]
            )
        if e.kind == "advances" and e.state == "open":
            agents.append(
                [
                    "Cash reconciliation",
                    f"{e.title} · KES {d['amount'] - d['returned'] - d['spent']:,.2f} unreconciled",
                    "advances",
                ]
            )
        if e.kind == "vehicles":
            when = date.fromisoformat(d["next"])
        if (
            e.state not in ("done", "rejected")
            and (e.due or e.kind == "vehicles")
            and when <= today + timedelta(days=14)
            and e.kind
            in (
                "tasks",
                "shifts",
                "maintenance",
                "assets",
                "vehicles",
                "documents",
                "subscriptions",
                "calendar",
                "guests",
                "incidents",
                "handover",
                "messages",
            )
        ):
            events.append([str(when), e.title, e.kind])
    for q in quotes.values():
        q.sort(key=lambda row: row["cost"])
    estimates["Recurring bills per month"] = bills.monthly_equivalent(db)
    items = {x.id: x for x in db.scalars(select(Item))}
    costs = {}
    for it in items.values():
        rooms[it.location or "Stockroom"].append(it.name)
        costs[it.name.casefold()] = it.last_price
    prices = {}
    missing = 0
    waste = 0
    movements = db.scalars(
        select(Movement).where(Movement.ts >= since).order_by(Movement.id)
    )
    for m in movements:
        it = items.get(m.item_id)
        if not it:
            continue
        if m.reason == "waste":
            waste += abs(m.delta) * (it.last_price or 0)
        if m.reason == "restock":
            if m.unit_price is None:
                missing += 1
            else:
                value = m.delta * m.unit_price
                paid[
                    "Kitchen"
                    if it.category == "food"
                    else "Cleaning"
                    if it.category in ("soap", "supplies")
                    else "Other stock"
                ] += value
                trend[str((m.ts).date())] += value
                prices.setdefault(it.name, []).append(m.unit_price)
    for name, vals in prices.items():
        if len(vals) > 1 and vals[-2] and vals[-1] > 1.10 * vals[-2]:
            agents.append(
                [
                    "Price watch",
                    f"{name} rose {100 * (vals[-1] / vals[-2] - 1):.1f}% since the previous restock.",
                    "history",
                ]
            )
    for event in db.scalars(
        select(UtilityEvent).where(
            UtilityEvent.void.is_(False),
            UtilityEvent.bill_id.is_(None),
            UtilityEvent.amount.is_not(None),
            UtilityEvent.at >= first,
        )
    ):
        paid[event.service.title()] += event.amount
        trend[str(event.at.date())] += event.amount
    for bill in db.scalars(
        select(BillPayment).where(BillPayment.paid_on.between(first, today))
    ):
        paid["Bills"] += bill.amount
        trend[str(bill.paid_on)] += bill.amount
    for a in db.scalars(
        select(Audit).where(Audit.ts >= since).order_by(Audit.id.desc()).limit(250)
    ):
        timelines.append(
            [
                a.ts.isoformat() + "Z",
                a.actor,
                a.action,
                a.detail.get("title")
                or a.detail.get("item")
                or a.detail.get("kind", ""),
            ]
        )
    plan = active_plan(db)
    regular = settings.get_float(db, "household_size", 1) or 1
    scale = plan.data["people"] / regular if plan else 1
    forecast = []
    for it in items.values():
        rate = usage.burn_rate(db, it.id)
        daily = rate * (scale if it.category == "food" else 1)
        if not rate:
            continue
        forecast.append(
            dict(
                name=it.name,
                unit=it.unit,
                rate=round(daily, 2),
                cover=round(it.qty / daily, 1) if daily else None,
                point=round(daily * it.lead_time_days + it.par_level, 2),
                need=round(max(0, daily * 14 + it.par_level - it.qty), 2),
            )
        )
    forecast.sort(key=lambda x: x["cover"] if x["cover"] is not None else 1e9)
    recipes = []
    for rec in db.scalars(select(Recipe)):
        if not rec.ingredients:
            continue
        unknown = [
            i["item"]
            for i in rec.ingredients
            if costs.get(i["item"].casefold()) is None
        ]
        cost = sum(
            i["qty"] * (costs.get(i["item"].casefold()) or 0) for i in rec.ingredients
        )
        recipes.append([rec.name, round(cost / rec.servings, 2), len(unknown)])
    for name, rows in quotes.items():
        if len(rows) > 1:
            agents.append(
                [
                    "Procurement",
                    f"{name} · lowest recorded delivered unit price KES {rows[0]['cost']:,.2f} at {rows[0]['vendor']}.",
                    "prices",
                ]
            )
    overdue = [e for e in events if e[0] < str(today)]
    if overdue:
        agents.append(
            [
                "Schedule",
                f"{len(overdue)} past dates to review, starting with {sorted(overdue)[0][1]}.",
                "agenda",
            ]
        )
    if forecast:
        x = forecast[0]
        if x["cover"] is not None:
            agents.append(
                [
                    "Consumption",
                    f"{x['name']} has about {x['cover']} days of cover at the current rate.",
                    "forecast",
                ]
            )
    if missing:
        agents.append(
            [
                "Finance",
                f"{missing} restocks have no recorded price. Spending is incomplete.",
                "history",
            ]
        )
    if waste:
        agents.append(
            [
                "Waste",
                f"Recorded waste valued at KES {waste:,.2f} using latest available prices.",
                "history",
            ]
        )
    monthly = round(sum(paid.values()) / days * 30, 2)
    members = settings.get_float(db, "household_size")
    return dict(
        days=days,
        paid={k: round(v, 2) for k, v in paid.items()},
        limits=limits,
        trend=sorted(trend.items()),
        total=round(sum(paid.values()), 2),
        monthly=monthly,
        annual=round(monthly * 12, 2),
        per_person=round(sum(paid.values()) / members, 2) if members else None,
        missing=missing,
        waste=round(waste, 2),
        estimates=dict(estimates),
        recipes=recipes,
        quotes=quotes,
        forecast=forecast,
        agents=agents,
        events=sorted(events),
        timeline=timelines,
        rooms=rooms,
        mode=plan.data["mode"] if plan else "Normal",
    )
