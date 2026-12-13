"""Boda dispatch. Approved order -> call bodas one at a time (by priority) until one presses 1.
The accepting boda gets the full list by SMS. If nobody accepts, the owner is notified to retry or shop themselves."""
import os
from sqlalchemy import select
from app.db import now
from app.models import Boda, Dispatch, Draft
from execution import delivery, dialer, notify, settings


def _pub() -> str:
    return os.getenv("PUBLIC_URL", "").rstrip("/")


def ready(s) -> str | None:
    if s.info.get("home"):
        return "Automatic calls are unavailable for this home. Share your shopping list manually."
    if not dialer.DIALER.configured():
        return "Calling is not set up yet (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM)"
    if not _pub().startswith("https://"):
        return "PUBLIC_URL must be your https app address"
    if not settings.get(s, "pickup_location") or not settings.get(s, "delivery_address"):
        return "Set the pickup location and delivery address in Settings first"
    if not s.scalar(select(Boda).where(Boda.active.is_(True)).limit(1)):
        return "Add at least one boda number first"
    return None


def voice_text(s, d: Draft) -> str:
    n = len(d.payload.get("lines", []))
    return (f"Hello. House order. {n} items to buy at {settings.get(s, 'pickup_location')}, "
            f"and deliver to {settings.get(s, 'delivery_address')}. Press 1 to accept, or 2 to decline.")


def sms_text(s, d: Draft) -> str:
    out = f"House order #{d.id}\nBuy at {settings.get(s, 'pickup_location')}:\n{delivery.shopping_text(d.payload)}\nDeliver to: {settings.get(s, 'delivery_address')}"
    phone = settings.get(s, "house_phone")
    return out + (f"\nContact: {phone}" if phone else "")


def _set(disp: Dispatch, status: str):
    disp.status, disp.updated_at = status, now()


def start(s, draft: Draft):
    draft.fulfilment = "boda"
    draft.attempt = (draft.attempt or 0) + 1
    draft.fulfil_status = "dispatching"
    return _next(s, draft)


def _next(s, draft: Draft):
    tried = {x.boda_id for x in s.scalars(select(Dispatch).where(Dispatch.draft_id == draft.id, Dispatch.attempt == draft.attempt))}
    for boda in s.scalars(select(Boda).where(Boda.active.is_(True)).order_by(Boda.priority, Boda.id)):
        if boda.id in tried:
            continue
        disp = Dispatch(draft_id=draft.id, boda_id=boda.id, attempt=draft.attempt, status="calling")
        s.add(disp)
        s.flush()
        sid = dialer.DIALER.call(boda.phone, f"{_pub()}/api/twilio/voice/{disp.id}", f"{_pub()}/api/twilio/status/{disp.id}")
        if sid:
            disp.twilio_sid = sid
            return disp
        _set(disp, "failed")
    draft.fulfil_status = "unassigned"
    notify.notify(s, ("owner",), "No boda available", f"Nobody accepted order #{draft.id}. Open the app to retry or shop yourself.")
    return None


def accept(s, disp: Dispatch) -> str:
    if disp.status != "calling":
        return "stale"
    d = s.get(Draft, disp.draft_id)
    taken = s.scalar(select(Dispatch).where(Dispatch.draft_id == d.id, Dispatch.attempt == d.attempt, Dispatch.status == "accepted"))
    if taken:
        _set(disp, "declined")
        return "taken"
    _set(disp, "accepted")
    d.fulfil_status = "accepted"
    boda = s.get(Boda, disp.boda_id)
    dialer.DIALER.sms(boda.phone, sms_text(s, d))
    notify.notify(s, ("owner", "helper"), "Boda on the way", f"{boda.name} accepted order #{d.id}.")
    return "ok"


def decline(s, disp: Dispatch):
    if disp.status == "calling":
        _set(disp, "declined")
        _next(s, s.get(Draft, disp.draft_id))


def on_status(s, disp: Dispatch, call_status: str):
    # Call ended while we were still waiting for a keypress: unanswered, busy, failed, or hung up.
    if disp.status == "calling" and call_status in ("no-answer", "busy", "failed", "canceled", "completed"):
        _set(disp, "no_answer")
        _next(s, s.get(Draft, disp.draft_id))
