import hashlib
import hmac
import os
from fastapi import Depends, Header, HTTPException
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.orm import Session
from app.db import SessionLocal
from app.models import User

SECRET = os.getenv("SECRET_KEY", "dev-secret-change-me")
ser = URLSafeTimedSerializer(SECRET)
photo_ser = URLSafeTimedSerializer(SECRET, salt="photo")


def hash_pin(pin: str) -> str:
    return hashlib.sha256((SECRET + pin).encode()).hexdigest()


def session_stamp(u):
    return hmac.digest(SECRET.encode(), f"{u.id}:{u.pin_hash}".encode(), "sha256").hex()


def session_for(u):
    return {"token": ser.dumps([u.id, session_stamp(u)]), "role": u.role, "name": u.name}


def get_db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def current_user(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "not signed in")
    try:
        payload = ser.loads(authorization[7:], max_age=60 * 60 * 24 * 30)
    except BadSignature:
        raise HTTPException(401, "session expired")
    if not isinstance(payload, list) or len(payload) != 2:
        raise HTTPException(401, "please sign in again")
    uid, stamp = payload
    u = db.get(User, uid)
    if not u or not hmac.compare_digest(stamp, session_stamp(u)):
        raise HTTPException(401, "unknown user")
    return u


def owner_only(u: User = Depends(current_user)) -> User:
    if u.role != "owner":
        raise HTTPException(403, "owner only")
    return u
