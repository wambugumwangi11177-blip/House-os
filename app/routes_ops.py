"""Boda contacts, Twilio webhooks, dispatch controls, web push, expiry batches."""
import os
import urllib.parse
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse

from app.auth import original_db, current_user, get_db, owner_only
from app.models import Boda, Draft, Dispatch, PushSub
from execution import batches, dispatch, phones

r = APIRouter(prefix="/api")


# ---------- bodas (owner) ----------
class BodaIn(BaseModel):
    name: str
    phone: str
    priority: Optional[int] = None


def _boda_out(b: Boda):
    return {"id": b.id, "name": b.name, "phone": b.phone, "priority": b.priority}


@r.get("/bodas")
def bodas(db=Depends(get_db), u=Depends(owner_only)):
    return [_boda_out(b) for b in db.scalars(select(Boda).where(Boda.active.is_(True)).order_by(Boda.priority, Boda.id))]


@r.post("/bodas")
def add_boda(b: BodaIn, db=Depends(get_db), u=Depends(owner_only)):
    if not b.name.strip() or len(b.name) > 60:
        raise HTTPException(422, "name required (max 60 characters)")
    try:
        phone = phones.normalize(b.phone)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if db.scalar(select(Boda).where(Boda.phone == phone, Boda.active.is_(True))):
        raise HTTPException(409, "that number is already in the list")
    n = len(db.scalars(select(Boda).where(Boda.active.is_(True))).all())
    row = Boda(name=b.name.strip(), phone=phone, priority=b.priority or n + 1)
    db.add(row)
    db.commit()
    return _boda_out(row)


@r.delete("/bodas/{id}")
def remove_boda(id: int, db=Depends(get_db), u=Depends(owner_only)):
    row = db.get(Boda, id)
    if not row:
        raise HTTPException(404, "not found")
    row.active = False
    db.commit()
    return {"ok": True}


# ---------- dispatch controls (owner) ----------
def _approved_order(db, id):
    d = db.get(Draft, id, with_for_update=True)
    if not d or d.kind != "order" or d.status != "approved":
        raise HTTPException(404, "no approved order with that id")
    return d


@r.post("/drafts/{id}/dispatch")
def redispatch(id: int, db=Depends(get_db), u=Depends(owner_only)):
    d = _approved_order(db, id)
    if d.fulfil_status in ("dispatching", "accepted"):
        raise HTTPException(409, "a boda is already on this order")
    problem = dispatch.ready(db)
    if problem:
        raise HTTPException(422, problem)
    dispatch.start(db, d)
    db.commit()
    return {"fulfil_status": d.fulfil_status}


@r.post("/drafts/{id}/self")
def shop_myself(id: int, db=Depends(get_db), u=Depends(owner_only)):
    d = _approved_order(db, id)
    if d.fulfil_status == "accepted":
        raise HTTPException(409, "a boda already accepted this order")
    for x in db.scalars(select(Dispatch).where(Dispatch.draft_id == d.id, Dispatch.status == "calling")):
        x.status = "declined"  # stop escalating
    d.fulfilment, d.fulfil_status = "self", "self"
    db.commit()
    return {"fulfil_status": d.fulfil_status}


# ---------- Twilio webhooks ----------
async def _verified(request: Request) -> dict:
    token = os.getenv("TWILIO_AUTH_TOKEN")
    if not token:
        raise HTTPException(503, "not configured")
    params = dict(urllib.parse.parse_qsl((await request.body()).decode(), keep_blank_values=True))
    url = os.getenv("PUBLIC_URL", "").rstrip("/") + request.url.path
    if not RequestValidator(token).validate(url, params, request.headers.get("X-Twilio-Signature", "")):
        raise HTTPException(403, "bad signature")
    return params


def _xml(vr: VoiceResponse) -> Response:
    return Response(str(vr), media_type="application/xml")


def _lock(db, id):
    return db.scalar(select(Dispatch).where(Dispatch.id == id).with_for_update())


@r.post("/twilio/voice/{id}")
async def tw_voice(id: int, request: Request, db=Depends(original_db)):
    await _verified(request)
    disp = _lock(db, id)
    vr = VoiceResponse()
    if not disp or disp.status != "calling":
        vr.say("This request is no longer available. Goodbye.")
        vr.hangup()
        return _xml(vr)
    g = Gather(num_digits=1, action=f"{os.getenv('PUBLIC_URL', '').rstrip('/')}/api/twilio/gather/{id}", method="POST", timeout=8)
    g.say(dispatch.voice_text(db, db.get(Draft, disp.draft_id)))
    vr.append(g)
    vr.say("No response received. Goodbye.")
    vr.hangup()
    return _xml(vr)


@r.post("/twilio/gather/{id}")
async def tw_gather(id: int, request: Request, db=Depends(original_db)):
    p = await _verified(request)
    disp = _lock(db, id)
    vr = VoiceResponse()
    if disp and p.get("Digits") == "1":
        res = dispatch.accept(db, disp)
        vr.say("Thank you. The list has been sent by text message. Goodbye." if res == "ok"
               else "Sorry, this job was already taken. Goodbye.")
    else:
        if disp:
            dispatch.decline(db, disp)
        vr.say("Okay. Goodbye.")
    db.commit()
    vr.hangup()
    return _xml(vr)


@r.post("/twilio/status/{id}")
async def tw_status(id: int, request: Request, db=Depends(original_db)):
    p = await _verified(request)
    disp = _lock(db, id)
    if disp:
        dispatch.on_status(db, disp, p.get("CallStatus", ""))
        db.commit()
    return Response(status_code=204)


# ---------- web push ----------
class PushIn(BaseModel):
    endpoint: str
    keys: dict[str, str]


@r.get("/push/key")
def push_key(u=Depends(current_user)):
    key = os.getenv("VAPID_PUBLIC_KEY")
    if not key:
        raise HTTPException(503, "notifications are not set up on the server yet")
    return {"key": key}


@r.post("/push/subscribe")
def push_subscribe(b: PushIn, db=Depends(get_db), u=Depends(current_user)):
    if not b.endpoint.startswith("https://") or len(b.endpoint) > 500 or not b.keys.get("p256dh") or not b.keys.get("auth"):
        raise HTTPException(422, "bad subscription")
    row = db.scalar(select(PushSub).where(PushSub.endpoint == b.endpoint))
    if row:
        row.user_id, row.p256dh, row.auth = u.id, b.keys["p256dh"], b.keys["auth"]
    else:
        db.add(PushSub(user_id=u.id, endpoint=b.endpoint, p256dh=b.keys["p256dh"], auth=b.keys["auth"]))
    db.commit()
    return {"ok": True}


class UnsubIn(BaseModel):
    endpoint: str


@r.post("/push/unsubscribe")
def push_unsubscribe(b: UnsubIn, db=Depends(get_db), u=Depends(current_user)):
    row = db.scalar(select(PushSub).where(PushSub.endpoint == b.endpoint, PushSub.user_id == u.id))
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}


# ---------- expiry batches ----------
@r.get("/items/{id}/batches")
def item_batches(id: int, db=Depends(get_db), u=Depends(current_user)):
    return [{"id": b.id, "qty": b.qty, "expiry_date": b.expiry_date.isoformat()} for b in batches.for_item(db, id)]


@r.post("/batches/{id}/discard")
def discard_batch(id: int, db=Depends(get_db), u=Depends(current_user)):
    try:
        item = batches.discard(db, id, u.id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    db.commit()
    return {"item": item.name, "qty": item.qty}
