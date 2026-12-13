"""The existing home stays in public. New homes have separate PostgreSQL schemas.
Only this module accesses the shared registry. Tenant sessions never change search_path.
"""
import hashlib
import re
import secrets
from datetime import timedelta
from functools import lru_cache

from fastapi import HTTPException
from sqlalchemy import Column, DateTime, MetaData, String, Table, create_engine, delete, select
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from app.db import Base, SessionLocal, engine, now
from app.models import User, Setting

registry = MetaData()
homes = Table("household_registry", registry, Column("code", String(12), primary_key=True),
              Column("label", String(60), nullable=False), Column("created", DateTime, nullable=False))
invitations = Table("household_invites", registry, Column("digest", String(64), primary_key=True),
                    Column("expires", DateTime, nullable=False))


def digest(value):
    return hashlib.sha256(value.strip().encode()).hexdigest()


def initialize():
    registry.create_all(engine)
    with engine.connect() as conn:
        codes = list(conn.scalars(select(homes.c.code)))
    for code in codes:
        Base.metadata.create_all(bind_for(code))


def home_codes():
    with engine.connect() as conn:
        return ["", *conn.scalars(select(homes.c.code))]


def issue_invite(db):
    if db.info.get("home"):
        raise HTTPException(403, "Only the hosting owner can issue household invitations")
    key = secrets.token_urlsafe(24)
    db.execute(delete(invitations).where(invitations.c.expires <= now()))
    db.execute(invitations.insert().values(digest=digest(key), expires=now()+timedelta(days=2)))
    db.commit()
    return {"invite": key, "hours": 48}


@lru_cache(maxsize=32)
def bind_for(code):
    if not re.fullmatch("[A-F0-9]{12}", code):
        raise HTTPException(401, "Invalid household or PIN")
    if engine.dialect.name == "sqlite":
        return create_engine(engine.url.set(database=engine.url.database+"."+code+".db"),
                             connect_args={"check_same_thread": False})
    return engine.execution_options(schema_translate_map={None: "home_"+code.lower()})


def open_home(code):
    if code.startswith("demo-"):
        from app.demo import open_demo
        return open_demo(code)
    if code == "":
        return SessionLocal()
    with engine.connect() as conn:
        label = conn.scalar(select(homes.c.label).where(homes.c.code == code))
    if label is None:
        raise HTTPException(401, "Invalid household or PIN")
    return Session(bind_for(code), expire_on_commit=False, info={"home": code, "label": label})


def register(invite, label, pin):
    from app.auth import hash_pin
    label = label.strip()
    if not label:
        raise HTTPException(422, "Enter your household name")
    code = secrets.token_hex(6).upper()
    recovery = secrets.token_urlsafe(24)
    with engine.begin() as conn:
        used = conn.execute(delete(invitations).where(invitations.c.digest == digest(invite),
                                                     invitations.c.expires > now()))
        if used.rowcount != 1:
            raise HTTPException(403, "This invitation is invalid, expired or already used")
        conn.execute(homes.insert().values(code=code, label=label, created=now()))
        if engine.dialect.name == "postgresql":
            schema = "home_"+code.lower()
            conn.execute(CreateSchema(schema))
            bind = conn.execution_options(schema_translate_map={None: schema})
        else:
            bind = bind_for(code)
        Base.metadata.create_all(bind, checkfirst=False)
        with Session(bind) as db:
            db.add_all([User(name="Owner", role="owner", pin_hash=hash_pin(pin, code)),
                        User(name="Helper", role="helper", pin_hash=hash_pin(secrets.token_hex(32), code)),
                        Setting(key="recovery_digest", value=digest(recovery))])
            db.commit()
    return code, recovery
