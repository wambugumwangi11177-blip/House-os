import hashlib
import hmac
import os

from fastapi import Request, Depends, Header, HTTPException
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.orm import Session, object_session

from app.households import open_home
from app.models import User

SECRET = os.getenv("SECRET_KEY", "dev-secret-change-me")
ser = URLSafeTimedSerializer(SECRET)
photo_ser = URLSafeTimedSerializer(SECRET, salt="photo")


def hash_pin(pin: str, code="") -> str:
    if code:
        return hashlib.scrypt(
            pin.encode(),
            salt=hmac.digest(SECRET.encode(), code.encode(), "sha256"),
            n=16384,
            r=8,
            p=1,
            dklen=32,
        ).hex()
    return hashlib.sha256((SECRET + pin).encode()).hexdigest()


def session_stamp(u):
    return hmac.digest(SECRET.encode(), f"{u.id}:{u.pin_hash}".encode(), "sha256").hex()


def session_for(u):
    info = object_session(u).info
    code = info.get("home", "")
    return {
        "token": ser.dumps([u.id, session_stamp(u), code]),
        "role": u.role,
        "name": u.name,
        "household": code,
        "label": info.get("label", "My home"),
    }


def identity(authorization):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "not signed in")
    try:
        payload = ser.loads(authorization[7:], max_age=60 * 60 * 24 * 30)
    except BadSignature:
        raise HTTPException(401, "session expired")
    if not isinstance(payload, list) or len(payload) not in (2, 3):
        raise HTTPException(401, "please sign in again")
    # Older signed sessions only belong to the original home.
    return (*payload[:2], payload[2] if len(payload) == 3 else "")


def get_db(request: Request, authorization: str = Header(default="")):
    uid, stamp, code = identity(authorization)
    with open_home(code) as db:
        if db.info.get("demo") and request.url.path.startswith(
            (
                "/api/access",
                "/api/households",
                "/api/photos",
                "/api/push",
                "/api/work/member",
                "/api/settings",
                "/api/bodas",
            )
        ):
            raise HTTPException(403, "Unavailable in demo")
        user = db.get(User, uid)
        if not user or not hmac.compare_digest(stamp, session_stamp(user)):
            raise HTTPException(401, "please sign in again")
        if user.role not in ("helper", "owner"):
            segment = request.url.path.split("/")[2]
            scopes = {"work", "push"}
            if user.role in ("chef", "manager", "keeper"):
                scopes.update(
                    (
                        "tools",
                        "items",
                        "movements",
                        "recipes",
                        "meals",
                        "prep",
                        "drafts",
                        "batches",
                        "photos",
                        "chores",
                        "appliances",
                        "dashboard",
                    )
                )
            if segment not in scopes or user.role == "disabled":
                raise HTTPException(403, "Unavailable for this account")
        db.info["user"] = user
        yield db


def original_db():
    with open_home("") as db:
        yield db


def current_user(db: Session = Depends(get_db)) -> User:
    return db.info["user"]


def owner_only(u: User = Depends(current_user)) -> User:
    if u.role != "owner":
        raise HTTPException(403, "owner only")
    return u
