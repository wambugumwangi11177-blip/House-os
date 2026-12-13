from datetime import date, timedelta
from sqlalchemy import select
from app.models import Chore, ChoreLog


def is_due(c: Chore, d: date) -> bool:
    if c.frequency == "daily":
        return True
    if c.frequency == "weekly":
        return d.weekday() == c.day
    if c.frequency == "monthly":
        return d.day == c.day
    return False


def today_list(s, d: date | None = None) -> list[dict]:
    d = d or date.today()
    logs = {l.chore_id: l for l in s.scalars(select(ChoreLog).where(ChoreLog.on_date == d))}
    out = []
    for c in s.scalars(select(Chore).where(Chore.active.is_(True)).order_by(Chore.name)):
        if is_due(c, d):
            l = logs.get(c.id)
            out.append({"chore_id": c.id, "name": c.name, "needs_photo": c.needs_photo, "done": bool(l),
                        "log": l})
    return out


def complete(s, chore_id: int, user_id: int, photo_id: int | None = None, note: str = "", d: date | None = None) -> ChoreLog:
    d = d or date.today()
    c = s.get(Chore, chore_id)
    if not c or not c.active:
        raise ValueError("chore not found")
    if not is_due(c, d):
        raise ValueError("chore is not due today")
    existing = s.scalar(select(ChoreLog).where(ChoreLog.chore_id == chore_id, ChoreLog.on_date == d))
    if existing:
        return existing  # idempotent
    if c.needs_photo and not photo_id:
        raise ValueError("this chore needs a photo")
    l = ChoreLog(chore_id=chore_id, on_date=d, user_id=user_id, photo_id=photo_id, note=note[:200])
    s.add(l)
    return l


def report(s, days: int = 7) -> dict:
    today = date.today()
    rows, due_total, done_total = [], 0, 0
    chores = list(s.scalars(select(Chore).where(Chore.active.is_(True))))
    for i in range(days):
        d = today - timedelta(days=i)
        due = [c for c in chores if is_due(c, d)]
        done_ids = {l.chore_id for l in s.scalars(select(ChoreLog).where(ChoreLog.on_date == d))}
        done = [c for c in due if c.id in done_ids]
        due_total += len(due)
        done_total += len(done)
        rows.append({"date": d.isoformat(), "due": len(due), "done": len(done),
                     "missed": [c.name for c in due if c.id not in done_ids]})
    return {"rate": round(100 * done_total / due_total) if due_total else None, "days": rows}
