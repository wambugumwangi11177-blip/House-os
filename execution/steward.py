"""Household-only evidence for the owner dashboard. Recomputed from current records."""

from collections import Counter, defaultdict
from datetime import timedelta, datetime, timezone
from statistics import median
from zoneinfo import ZoneInfo
from sqlalchemy import select
from app.models import Audit, Entry, Item, Movement, Recipe
from app.db import now
from execution import settings, budget, bills, prep

ZONE = ZoneInfo("Africa/Nairobi")


def local(ts):
    return ts.replace(tzinfo=timezone.utc).astimezone(ZONE).date()


def habits(db):
    counts = Counter(
        a.detail.get("title")
        for a in db.scalars(
            select(Audit).where(
                Audit.action == "meal logged", Audit.ts >= now() - timedelta(days=90)
            )
        )
    )
    return {name: n for name, n in counts.most_common() if name and n >= 2}


def preferences(db):
    return [
        x.title
        for x in db.scalars(
            select(Entry)
            .where(
                Entry.kind == "memory",
                Entry.state == "active",
                Entry.data["category"].as_string() == "Food",
            )
            .order_by(Entry.id.desc())
            .limit(8)
        )
    ]


def usage_patterns(db, today):
    history = defaultdict(Counter)
    for item, ts, delta in db.execute(
        select(Movement.item_id, Movement.ts, Movement.delta).where(
            Movement.reason == "use", Movement.ts >= now() - timedelta(days=57)
        )
    ):
        age = (today - local(ts)).days
        if 1 <= age <= 56:
            history[item][age] += max(0, -delta)
    rows = []
    for it in db.scalars(select(Item).order_by(Item.id)):
        h = history[it.id]
        if len(h) < 4 or max(h) < 21:
            continue
        weeks = max(h) // 7
        estimate = []
        for ahead in range(7):
            matches = [h[w * 7 - ahead] for w in range(1, weeks + 1)]
            estimate.append(sum(matches) / weeks)
        # Compare the most recent complete week with independent earlier weeks.
        totals = [sum(h[j] for j in range(i * 7 + 1, i * 7 + 8)) for i in range(weeks)]
        typical = median(totals[1:])
        mad = median(abs(v - typical) for v in totals[1:])
        unusual = (
            weeks >= 4
            and typical > 0
            and abs(totals[0] - typical) > max(3 * 1.4826 * mad, 0.35 * typical)
        )
        peak = max(range(7), key=estimate.__getitem__)
        peak_day = (
            (today + timedelta(days=peak)).strftime("%A")
            if estimate[peak] > 1.4 * sum(estimate) / 7
            else None
        )
        expected = sum(estimate)
        balance = it.qty
        runout = None
        for j, v in enumerate(estimate):
            balance -= v
            if balance < -1e-8:
                runout = str(today + timedelta(days=j))
                break
        rows.append(
            dict(
                name=it.name,
                unit=it.unit,
                weeks=weeks,
                observations=len(h),
                peak=peak_day,
                expected=round(expected, 3),
                qty=it.qty,
                short=round(max(0, expected - it.qty), 3),
                runout=runout,
                unusual=unusual,
                last=round(totals[0], 3),
                typical=round(typical, 3),
            )
        )
    return sorted(
        rows, key=lambda x: (not x["unusual"], x["runout"] or "9999", not x["peak"])
    )


def summary(db):
    from app.utilities import summarize

    today = local(now())
    patterns = usage_patterns(db, today)
    counts = habits(db)
    food = preferences(db)
    notes = []

    def add(title, reason, page):
        notes.append([title, reason, page])

    for name in ("electricity", "water"):
        m = summarize(db, name)
        if m["cover"] is not None and m["cover"] <= 3:
            add(
                "Check prepaid " + name,
                f"About {m['cover']} days left at {m['daily']} {m['unit']}/day. Confirm the balance before buying units.",
                "meters",
            )
        if m["alerts"]:
            add(name.title() + " check", m["alerts"][-1], "meters")
    funds = budget.status(db)
    due = sum(b.amount for b in bills.due_soon(db))
    draft = funds["open_order_estimate"]
    if due or draft:
        add(
            "Plan this week's payments",
            f"KES {due:,.2f} due or overdue + KES {draft:,.2f} priced draft items = KES {due + draft:,.2f}. {funds['unpriced_lines']} unpriced lines excluded.",
            "finance",
        )
    guests = list(
        db.scalars(
            select(Entry).where(
                Entry.kind == "guests",
                Entry.state.notin_(["archived", "rejected", "done"]),
                Entry.due <= today + timedelta(days=6),
            )
        )
    )
    visits = [g for g in guests if g.data.get("until", "") >= str(today)]
    if visits:
        guest = max(
            sum(
                g.data["people"]
                for g in visits
                if g.due <= today + timedelta(days=i)
                and g.data["until"] >= str(today + timedelta(days=i))
            )
            for i in range(7)
        )
        add(
            "Prepare for visitors",
            f"Up to {guest} visitors this week. Compare meal quantities, cleaning stock and costs for the full headcount.",
            "planner",
        )
    for row in patterns:
        if row["unusual"]:
            add(
                row["name"] + " usage changed",
                f"{row['last']} {row['unit']} last week vs a median of {row['typical']} across {row['weeks'] - 1} prior weeks. Check logs and recent guests.",
                "history",
            )
    short = [x for x in patterns if x["runout"]]
    if short:
        x = short[0]
        add(
            "Check " + x["name"] + " by " + x["runout"],
            f"{x['qty']} {x['unit']} left, about {x['expected']} needed in 7 days based on {x['weeks']} weeks of use. Check pending deliveries.",
            "forecast",
        )
    pantry = {
        i.name.lower(): i
        for i in db.scalars(select(Item).where(Item.category == "food"))
    }
    choices = []
    for r in prep.can_cook(db):
        if settings.get(db, "taste_" + str(r.id)) == "avoid":
            continue
        soon = [
            x["item"]
            for x in r.ingredients
            if pantry[x["item"]].expiry_date
            and pantry[x["item"]].expiry_date <= today + timedelta(days=3)
        ]
        n = counts.get(r.name, 0)
        favorite = settings.get(db, "taste_" + str(r.id)) == "favorite"
        score = (bool(soon), favorite, n)
        reason = (
            (("Use soon · " + ", ".join(soon) + ". ") if soon else "")
            + ("Marked favourite. " if favorite else "")
            + (f"Cooked {n} times in 90 days. " if n else "")
        )
        choices.append((score, r.name, reason, r.id))
    dish = None
    if choices:
        _, name, reason, dish = max(choices)
        add(
            "Cook " + name,
            reason
            + "Tracked ingredients available at original servings. Check extras and dietary needs.",
            "recipes",
        )
    return dict(
        notes=notes, patterns=patterns, frequent=counts, preferences=food, dish=dish
    )
