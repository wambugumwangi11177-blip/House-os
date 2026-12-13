import base64
import hashlib
import secrets
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from app.auth import current_user, owner_only, get_db, hash_pin
from app.db import now
from app.models import Entry, User, Audit, Item, VaultFile, Operation, PushSub
from execution.modules import (
    MODULES,
    ROLES,
    PERSONAL,
    MANAGED,
    allowed,
    visible,
    validate,
    calculation,
)
from execution import settings

r = APIRouter(prefix="/api/work")


def audit(db, u, action, **detail):
    db.add(Audit(actor=u.name, action=action, detail=detail))


def once(db, u, key):
    key = hashlib.sha256(f"{u.id}:{key}".encode()).hexdigest()
    db.add(Operation(key=key, actor_id=u.id))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Already recorded. Refresh to see the result.")


def can_add(u, k):
    return k in allowed(u) and (
        u.role == "owner" or k in PERSONAL or u.role == "manager" and k in MANAGED
    )


def actions(u, e):
    if e.state == "pending":
        return ["approve", "reject"] if u.role == "owner" else []
    if e.state == "open" and (
        u.role == "owner"
        or u.id == e.assignee
        or u.role == "manager"
        and e.kind in MANAGED
    ):
        return ["acknowledge" if e.kind in ("handover", "messages") else "complete"]
    if e.state in ("active", "done", "rejected", "approved") and u.role == "owner":
        return ["archive"]
    return []


def entry_out(u, e, names):
    return dict(
        id=e.id,
        kind=e.kind,
        title=e.title,
        due=e.due,
        state=e.state,
        data=e.data,
        created=e.created,
        actor=names.get(e.actor_id),
        assigned=names.get(e.assignee),
        actions=actions(u, e),
        values=calculation(e.kind, e.data),
    )


@r.get("")
def work(db=Depends(get_db), u=Depends(current_user)):
    names = {x.id: x.name for x in db.scalars(select(User).order_by(User.id))}
    entries = [
        entry_out(u, e, names)
        for e in db.scalars(
            select(Entry)
            .where(Entry.state != "archived")
            .order_by(Entry.due, Entry.id.desc())
        )
        if visible(u, e)
    ]
    return dict(
        me=u.name,
        modules={
            k: [*meta, can_add(u, k)] for k, meta in MODULES.items() if k in allowed(u)
        },
        entries=entries,
        people=[
            dict(id=x.id, name=x.name, role=x.role)
            for x in db.scalars(select(User).where(User.role != "disabled"))
            if u.role in ("owner", "manager") or x.id == u.id or x.role == "owner"
        ],
        roles=ROLES if u.role == "owner" else [],
    )


class Record(BaseModel):
    kind: str
    title: str = Field(min_length=1, max_length=120)
    due: date | None = None
    data: dict[str, str | float | int] = Field(default_factory=dict, max_length=15)
    file: str | None = Field(default=None, max_length=2_800_000)
    key: str = Field(min_length=10, max_length=100)


@r.post("")
def create(b: Record, db=Depends(get_db), u=Depends(current_user)):
    if not can_add(u, b.kind):
        raise HTTPException(403, "Not available for this role")
    if not b.title.strip():
        raise HTTPException(422, "A name is required")
    if b.kind == "counts":
        item = db.scalar(
            select(Item)
            .where(func.lower(Item.name) == b.title.strip().lower())
            .with_for_update()
        )
        if not item:
            raise HTTPException(422, "Use an existing stock item name")
        b.data["expected"] = item.qty
    d = validate(b.kind, b.data)
    if "until" in d and (not b.due or date.fromisoformat(d["until"]) < b.due):
        raise HTTPException(422, "Check start and end dates")
    if "staff" in d:
        member = db.get(User, d["staff"])
        if (
            not member
            or member.role == "disabled"
            or (
                u.role not in ("owner", "manager")
                and member.role != "owner"
                and member.id != u.id
            )
        ):
            raise HTTPException(422, "Select an active recipient")
    if b.kind == "guests" and not d["people"]:
        raise HTTPException(422, "Enter a guest count")
    once(db, u, b.key)
    state = {
        "approve": "pending",
        "work": "open",
        "reference": "active",
        "review": "open",
    }[MODULES[b.kind][4]]
    e = Entry(
        kind=b.kind,
        title=b.title.strip(),
        due=b.due,
        actor_id=u.id,
        assignee=d.get("staff"),
        data=d,
        state=state,
    )
    db.add(e)
    db.flush()
    if b.file:
        if b.kind not in ("claims", "documents", "incidents") or db.info.get("demo"):
            raise HTTPException(403, "Files unavailable here")
        try:
            head, content = b.file.split(",", 1)
            mime = head.split(";")[0].removeprefix("data:")
            raw = base64.b64decode(content, validate=True)
            magic = {
                "application/pdf": b"%PDF-",
                "image/jpeg": b"\xff\xd8",
                "image/png": b"\x89PNG",
            }
            if b.kind=="documents" and len(raw)>48:
                magic["application/x-house-vault"]=b"HOS1"
            if (
                mime not in magic
                or not raw.startswith(magic[mime])
                or len(raw) > (2000100 if mime=="application/x-house-vault" else 2000000)
            ):
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Choose a PDF, PNG or JPEG up to 2 MB")
        db.add(VaultFile(entry_id=e.id, mime=mime, data=raw))
        e.data = d | {"attachment": True,"encrypted":mime=="application/x-house-vault"}
    audit(db, u, "created", kind=e.kind, record=e.id, title=e.title)
    db.commit()
    if e.assignee and e.assignee!=u.id and e.kind in {"tasks","shifts","messages","handover"}:
        from execution.notify import assignment
        assignment(db,e.assignee)
        db.commit()
    return {"id": e.id, "state": state}


@r.get("/file/{id}")
def attachment(id: int, db=Depends(get_db), u=Depends(current_user)):
    e = db.get(Entry, id)
    if not e or not visible(u, e) or e.state == "archived":
        raise HTTPException(404, "File unavailable")
    f = db.get(VaultFile, id)
    if not f:
        raise HTTPException(404, "File unavailable")
    return Response(
        f.data,
        media_type=f.mime,
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": "attachment",
            "X-Content-Type-Options": "nosniff",
        },
    )


@r.post("/entry/{id}/{action}")
def transition(id: int, action: str, db=Depends(get_db), u=Depends(current_user)):
    e = db.get(Entry, id, with_for_update=True)
    if not e or not visible(u, e):
        raise HTTPException(404, "Record not found")
    if action not in actions(u, e):
        raise HTTPException(409, "This decision is unavailable")
    e.state = {
        "complete": "done",
        "approve": "approved",
        "reject": "rejected",
        "archive": "archived",
        "acknowledge": "done",
    }[action]
    if action == "approve" and e.kind == "plans":
        from execution import reorder, budget

        lines = e.data.get("lines", [])
        if lines:
            estimate, unknown = budget.estimate_lines(db, lines)
            if unknown or estimate > e.data["amount"]:
                raise HTTPException(
                    422,
                    "Resolve missing prices or revise this plan’s spending ceiling.",
                )
            reorder.merge_lines(db, lines)
        for text in e.data.get("checklist", []):
            db.add(
                Entry(
                    kind="tasks",
                    title=text,
                    due=e.due,
                    actor_id=u.id,
                    state="open",
                    data={"place": e.title, "note": "Owner checklist"},
                )
            )
        settings.put(db, "active_plan", e.id)
    audit(db, u, action, kind=e.kind, record=id, title=e.title)
    db.commit()
    return {"state": e.state}


class Member(BaseModel):
    name: str = Field(min_length=1, max_length=45)
    role: str
    pin: str = Field(pattern=r"^[0-9]{6,12}$")


@r.post("/member")
def member(b: Member, db=Depends(get_db), u=Depends(owner_only)):
    name = b.name.strip()
    if (
        b.role not in ROLES
        or not name
        or name.casefold() in ("owner", "helper", "staff")
    ):
        raise HTTPException(422, "Choose a unique name and role")
    hashed = hash_pin(b.pin, db.info.get("home", ""))
    if any(
        x.name.casefold() == name.casefold() or x.pin_hash == hashed
        for x in db.scalars(select(User))
    ):
        raise HTTPException(409, "Choose a different name and PIN")
    user = User(name=name, role=b.role, pin_hash=hashed)
    db.add(user)
    audit(db, u, "member added", title=name, role=b.role)
    db.commit()
    return {"id": user.id}


@r.post("/member/{id}/disable")
def disable(id: int, db=Depends(get_db), u=Depends(owner_only)):
    x = db.get(User, id, with_for_update=True)
    if not x or x.role not in ROLES:
        raise HTTPException(404, "No active team account")
    x.role = "disabled"
    x.pin_hash = secrets.token_hex(32)
    for row in db.scalars(select(PushSub).where(PushSub.user_id == id)):
        db.delete(row)
    audit(db, u, "access revoked", title=x.name)
    db.commit()
    return {"disabled": True}


@r.get("/admin")
def admin(db=Depends(get_db), u=Depends(owner_only)):
    if db.info.get("home"):
        raise HTTPException(403, "Hosting owner only")
    from app.households import homes, invitations

    return {
        "households": 1 + db.scalar(select(func.count()).select_from(homes)),
        "last30": db.scalar(
            select(func.count())
            .select_from(homes)
            .where(homes.c.created >= now() - timedelta(days=30))
        ),
        "open_invites": db.scalar(
            select(func.count())
            .select_from(invitations)
            .where(invitations.c.expires > now())
        ),
        "backup": settings.get(db, "job_backup", "Not recorded"),
        "morning": settings.get(db, "job_morning", "Not recorded"),
        "evening": settings.get(db, "job_evening", "Not recorded"),
    }
