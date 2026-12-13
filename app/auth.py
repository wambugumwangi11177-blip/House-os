import hashlib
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
        uid = ser.loads(authorization[7:], max_age=60 * 60 * 24 * 30)
    except BadSignature:
        raise HTTPException(401, "session expired")
    u = db.get(User, uid)
    if not u:
        raise HTTPException(401, "unknown user")
    return u


def owner_only(u: User = Depends(current_user)) -> User:
    if u.role != "owner":
        raise HTTPException(403, "owner only")
    return u
