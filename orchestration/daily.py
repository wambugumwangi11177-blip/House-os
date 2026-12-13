"""Scheduled jobs (Railway cron services):
python -m orchestration.daily morning   # 04:00 UTC = 07:00 Nairobi
python -m orchestration.daily evening   # 14:00 UTC = 17:00 Nairobi
"""

import sys
from datetime import date
from app.db import Base, SessionLocal, engine
from execution import appliances, bills, chores, expiry, notify, reorder


def morning(s) -> dict:
    from execution.routines import materialize
    materialize(s,date.today())
    from execution import settings

    d = (
        reorder.upsert_order_draft(s)
        if settings.get(s, "autonomy", "Prepare") == "Prepare"
        else None
    )
    if settings.get(s, "autonomy") == "Recommend":
        suggestions = reorder.build_order_lines(s)
        if suggestions:
            notify.notify(
                s,
                ("owner",),
                "Restock recommendations",
                f"{len(suggestions)} items to review",
            )
    n = len(d.payload["lines"]) if d else 0
    if n:
        notify.notify(
            s,
            ("owner",),
            "Order draft ready",
            f"{n} item(s) need restocking. Open the app to approve.",
        )
    due = [b for b in bills.due_soon(s, 2)]
    if due:
        names = ", ".join(
            f"{b.name} ({'overdue' if b.next_due < date.today() else b.next_due.strftime('%d %b')})"
            for b in due
        )
        notify.notify(s, ("owner",), "Bills due", names)
    exp = expiry.expiring_batches(s, 2)
    if exp:
        names = ", ".join(
            f"{e['name']} {'expired' if e['expired'] else e['expiry_date'][5:]}"
            for e in exp[:6]
        )
        notify.notify(s, ("owner", "helper"), "Expiring soon", names)
    al = [a for a in appliances.alerts(s, 7)]
    if al:
        notify.notify(
            s,
            ("owner",),
            "Appliance reminder",
            ", ".join(f"{a['appliance']} {a['type']}" for a in al[:4]),
        )
    return {
        "order_lines": n,
        "bills": len(due),
        "expiring": len(exp),
        "appliance": len(al),
    }


def evening(s) -> dict:
    todo = [c["name"] for c in chores.today_list(s) if not c["done"]]
    if todo:
        notify.notify(s, ("helper",), "Chores left today", ", ".join(todo[:5]))
    return {"chores_left": len(todo)}


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "morning"
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        out = {"morning": morning, "evening": evening}[mode](s)
        s.commit()
        print(mode, out)


if __name__ == "__main__":
    main()
