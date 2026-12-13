from datetime import timedelta
from sqlalchemy import select
from app.models import Entry, User, Routine, Audit


def materialize(s, today):
    owner = s.scalar(select(User).where(User.role == "owner"))
    made = 0
    for r in s.scalars(
        select(Routine)
        .where(Routine.enabled.is_(True), Routine.due <= today)
        .with_for_update()
    ):
        user = s.get(User, r.staff)
        if user.role == "disabled":
            r.enabled = False
            s.add(
                Audit(
                    actor="Steward", action="routine paused", detail={"title": r.title}
                )
            )
            continue
        # Collapse missed runs and avoid piling up duplicate unfinished work.
        existing = s.scalar(
            select(Entry).where(
                Entry.kind == "tasks",
                Entry.title == r.title,
                Entry.assignee == r.staff,
                Entry.state == "open",
            )
        )
        if not existing:
            s.add(
                Entry(
                    kind="tasks",
                    title=r.title,
                    actor_id=owner.id,
                    assignee=r.staff,
                    due=today,
                    state="open",
                    data={"staff": r.staff, "place": r.place, "routine": r.id},
                )
            )
            s.add(
                Audit(
                    actor="Steward", action="scheduled task", detail={"title": r.title}
                )
            )
            made += 1
        r.due += timedelta(days=r.interval * (1 + (today - r.due).days // r.interval))
    return made
