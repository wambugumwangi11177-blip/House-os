"""Web push. Env: VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY (generate with `python -m app.vapid`), VAPID_SUBJECT (mailto:you@x.com).
Failures never break the request that triggered them."""
import json
import logging
import os
from urllib.parse import urlsplit
from sqlalchemy import select
from app.models import PushSub, User

log = logging.getLogger("notify")


def _webpush_send(sub: PushSub, payload: dict) -> str:
    priv = os.getenv("VAPID_PRIVATE_KEY")
    try:
        url = urlsplit(sub.endpoint)
        host = url.hostname or ""
        allowed = host in {"fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com"}
        allowed |= host.endswith((".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com"))
        if not allowed or url.scheme != "https" or url.username or url.port not in (None, 443):
            return "fail"
    except ValueError:
        return "fail"
    if not priv:
        return "fail"
    try:
        from pywebpush import WebPushException, webpush
        try:
            webpush({"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}, json.dumps(payload),
                    vapid_private_key=priv, vapid_claims={"sub": os.getenv("VAPID_SUBJECT", "mailto:admin@example.com")},
                    ttl=3600, timeout=5)
            return "ok"
        except WebPushException as e:
            code = getattr(getattr(e, "response", None), "status_code", None)
            return "gone" if code in (404, 410) else "fail"
    except Exception as e:
        log.warning("push failed: %s", e)
        return "fail"


SEND = _webpush_send  # replaceable in tests


def notify(s, roles, title: str, body: str, url: str = "/") -> int:
    sent = 0
    subs = s.scalars(select(PushSub).join(User, User.id == PushSub.user_id).where(User.role.in_(list(roles)))).all()
    for sub in subs:
        res = SEND(sub, {"title": title, "body": "Sign in to review your household update.", "url": url})
        if res == "gone":
            s.delete(sub)
        elif res == "ok":
            sent += 1
    return sent


def assignment(s, recipient_id):
    if s.info.get("demo"):
        return
    for sub in s.scalars(select(PushSub).where(PushSub.user_id == recipient_id)):
        try:
            result=SEND(sub, {"title":"House OS", "body":"Sign in to review your inbox.", "url":"/"})
            if result=="gone":
                s.delete(sub)
        except Exception:
            log.warning("Assignment reminder unavailable")
