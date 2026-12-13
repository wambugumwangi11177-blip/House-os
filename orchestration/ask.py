from datetime import date
from sqlalchemy import select
from app.models import Item, Recipe
from execution import (
    appliances,
    bills,
    budget,
    chores,
    expiry,
    meals,
    prep,
    usage,
    validator,
)
from orchestration import directives, llm


def snapshot(s) -> dict:
    items = []
    for i in s.scalars(select(Item).order_by(Item.name).limit(300)):
        r = usage.burn_rate(s, i.id)
        c = usage.days_of_cover(i.qty, r)
        items.append(
            {
                "name": i.name,
                "category": i.category,
                "qty": i.qty,
                "unit": i.unit,
                "par": i.par_level,
                "burn_per_day": round(r, 3),
                "days_left": None if c is None else round(c, 1),
                "expires": i.expiry_date.isoformat() if i.expiry_date else None,
            }
        )
    return {
        "today": date.today().isoformat(),
        "items": items,
        "expiring_3d": [i.name for i in expiry.expiring(s)],
        "can_cook_now": [r.name for r in prep.can_cook(s)],
        "recipes": [r.name for r in s.scalars(select(Recipe))],
        "bills_due_7d": [
            {"name": b.name, "amount": b.amount, "due": b.next_due.isoformat()}
            for b in bills.due_soon(s)
        ],
        "appliance_alerts": appliances.alerts(s),
        "chores_today": {
            "due": len(chores.today_list(s)),
            "done": sum(1 for c in chores.today_list(s) if c["done"]),
        },
        "chore_completion_7d_pct": chores.report(s)["rate"],
        "meal_plan_7d": [
            {"date": m.on_date.isoformat(), "recipe_id": m.recipe_id}
            for m in meals.saved(s, date.today())
        ],
        "budget": budget.status(s),
    }


def _fallback(snap: dict, note: str = "") -> str:
    low = [i["name"] for i in snap["items"] if i["par"] and i["qty"] <= i["par"]]
    parts = [
        f"Low on: {', '.join(low)}." if low else "Nothing is below par.",
        f"Expiring soon: {', '.join(snap['expiring_3d'])}."
        if snap["expiring_3d"]
        else "Nothing expiring in 3 days.",
        f"You can cook now: {', '.join(snap['can_cook_now'])}."
        if snap["can_cook_now"]
        else "No saved recipe is fully in stock.",
    ]
    return " ".join(parts) + note


def handle(s, question: str, cloud=False, standard=False) -> dict:
    snap = snapshot(s)
    q = question.casefold()
    if any(x in q for x in ("preference", "memory", "remember", "house rule")):
        from app.models import Entry

        rows = s.scalars(
            select(Entry)
            .where(Entry.kind == "memory", Entry.state == "active")
            .order_by(Entry.id.desc())
            .limit(20)
        )
        return dict(
            answer="\n".join(e.title + " · " + e.data.get("note", "") for e in rows)
            or "Add preferences in Household memory.",
            staged=[],
            rejected=[],
            mode="rules",
        )
    from execution.steward import summary

    if not cloud or not llm.enabled_for(s):
        if any(
            k in q
            for k in (
                "briefing",
                "priorit",
                "focus on",
                "plan my day",
                "what needs",
                "what should",
                "leo",
            )
        ):
            notes = summary(s)["notes"]
            return dict(
                answer="\n".join(t + " · " + d for t, d, _ in notes[:6])
                or _fallback(snap),
                mode="rules",
                staged=[],
                rejected=[],
            )
        from execution.insights import analyze

        report = analyze(s)
        from execution.intelligence import classify

        intent = classify(q)
        answer = None
        services = [
            name
            for name, terms in (
                (
                    "electricity",
                    ("electricity", "kwh", "stima", "tokens", "power usage"),
                ),
                ("water", ("water", "maji")),
            )
            if any(t in q for t in terms)
        ]
        if services and not any(
            term in q for term in ("due", "overdue", "recipe", "cook")
        ):
            from app.utilities import summarize

            notes = []
            for name in services:
                d = summarize(s, name)
                units = "litres" if name == "water" else "kWh"
                daily = d["daily"]
                note = f"{name.title()} · KES {d['paid']:,.2f} in utility entries this month. "
                if daily is None:
                    note += "Add comparable meter readings spanning at least one day to measure usage."
                else:
                    note += f"{daily * (1000 if name == 'water' else 1):g} {units}/day over {d['span']} observed days."
                    if d["cover"] is not None:
                        note += f" About {d['cover']} days of prepaid units left."
                notes.append(note + " " + " ".join(d["alerts"]))
            answer = "\n".join(notes)
        elif intent == "finance":
            answer = f"Recorded over 30 days · KES {report['total']:,.2f}. Unpriced restocks excluded · {report['missing']}."
        elif intent == "stock":
            answer = "\n".join(
                f"{x['name']} · {x['cover']} days remaining"
                for x in report["forecast"][:8]
                if x["cover"] is not None
            )
        elif intent == "agenda":
            answer = (
                "\n".join(
                    day + " · " + title for day, title, _ in report["events"][:10]
                )
                or "No dates coming up in the household book."
            )
        elif intent == "bills":
            answer = (
                "\n".join(
                    f"{x['name']} · KES {x['amount']:,.2f} · {x['due']}"
                    for x in snap["bills_due_7d"]
                )
                or "No bills due within seven days."
            )
        elif intent == "vendors":
            answer = (
                "\n".join(
                    f"{name} · {rows[0]['vendor']} · KES {rows[0]['cost']}"
                    for name, rows in report["quotes"].items()
                )
                or "Add price quotes to compare suppliers."
            )
        elif intent == "work":
            c = snap["chores_today"]
            answer = f"Today · {c['done']} of {c['due']} chores complete."
        elif intent == "food":
            answer = (
                "In stock for · " + ", ".join(snap["can_cook_now"])
                if snap["can_cook_now"]
                else "No complete recipe in stock."
            )
        elif intent == "expiry":
            answer = (
                ", ".join(snap["expiring_3d"])
                or "No dated stock expiring within three days."
            )
        if answer:
            return dict(answer=answer, staged=[], rejected=[], mode="rules")
        return {
            "answer": _fallback(snap),
            "staged": [],
            "rejected": [],
            "mode": "rules",
        }
    try:
        if not llm.reserve(s):
            raise RuntimeError("Limit reached")
        info = summary(s)
        snap["household_signals"] = info["notes"][:8]
        snap["usage_patterns"] = info["patterns"][:12]
        snap["frequently_cooked"] = info["frequent"]
        snap["items"] = snap["items"][:120]
        out = llm.ask(directives.load("ask_dashboard"), question, snap, None, standard)
    except Exception:
        return {
            "answer": _fallback(
                snap, " (Assistant unavailable, showing rule-based summary.)"
            ),
            "staged": [],
            "rejected": [],
            "mode": "rules",
        }
    proposals = out.get("proposals")
    staged, rejected = validator.stage(
        s, proposals if isinstance(proposals, list) else []
    )
    return {
        "answer": out["answer"],
        "staged": staged,
        "rejected": rejected,
        "mode": "llm",
        "model": out.get("model", "OpenRouter"),
    }
