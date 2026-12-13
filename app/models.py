from datetime import date, datetime
from typing import Optional
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, now


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    role: Mapped[str] = mapped_column(String(10))  # owner | helper
    pin_hash: Mapped[str] = mapped_column(String(64))


class Item(Base):
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    category: Mapped[str] = mapped_column(String(20), default="food")  # food|supplies|soap|appliance|other
    unit: Mapped[str] = mapped_column(String(20), default="pcs")
    qty: Mapped[float] = mapped_column(Float, default=0)
    par_level: Mapped[float] = mapped_column(Float, default=0)
    reorder_qty: Mapped[float] = mapped_column(Float, default=0)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=1)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    location: Mapped[str] = mapped_column(String(50), default="")
    last_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # KES per unit


class Movement(Base):
    __tablename__ = "movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    delta: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(10))  # use|restock|waste|adjust
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)
    unit_price: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    photo_id: Mapped[Optional[int]] = mapped_column(ForeignKey("photos.id"), nullable=True)


class Recipe(Base):
    __tablename__ = "recipes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    servings: Mapped[int] = mapped_column(Integer, default=2)
    ingredients: Mapped[list] = mapped_column(JSON, default=list)  # [{"item": "rice", "qty": 0.5}]


class Draft(Base):
    __tablename__ = "drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # order | recipe
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|approved|rejected|received
    source: Mapped[str] = mapped_column(String(10), default="rules")  # rules|llm|user
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    decided_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    fulfilment: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)  # self | boda
    fulfil_status: Mapped[Optional[str]] = mapped_column(String(14), nullable=True)  # self|dispatching|accepted|unassigned
    attempt: Mapped[int] = mapped_column(Integer, default=0)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)
    actor: Mapped[str] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class Photo(Base):
    __tablename__ = "photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    mime: Mapped[str] = mapped_column(String(30))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200), default="")


class Bill(Base):
    __tablename__ = "bills"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    amount: Mapped[float] = mapped_column(Float, default=0)  # KES
    frequency: Mapped[str] = mapped_column(String(10), default="monthly")  # weekly|monthly|yearly|once
    next_due: Mapped[date] = mapped_column(Date)
    due_day: Mapped[int] = mapped_column(Integer, default=1)
    autopay: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(String(200), default="")


class BillPayment(Base):
    __tablename__ = "bill_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id"), index=True)
    amount: Mapped[float] = mapped_column(Float)
    paid_on: Mapped[date] = mapped_column(Date)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))


class Chore(Base):
    __tablename__ = "chores"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    frequency: Mapped[str] = mapped_column(String(10), default="daily")  # daily|weekly|monthly
    day: Mapped[int] = mapped_column(Integer, default=0)  # weekly: 0=Mon..6=Sun; monthly: day of month
    needs_photo: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ChoreLog(Base):
    __tablename__ = "chore_logs"
    __table_args__ = (UniqueConstraint("chore_id", "on_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    chore_id: Mapped[int] = mapped_column(ForeignKey("chores.id"), index=True)
    on_date: Mapped[date] = mapped_column(Date)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    photo_id: Mapped[Optional[int]] = mapped_column(ForeignKey("photos.id"), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)


class Appliance(Base):
    __tablename__ = "appliances"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    location: Mapped[str] = mapped_column(String(50), default="")
    purchase_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    warranty_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    service_interval_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_service: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    contact_name: Mapped[str] = mapped_column(String(80), default="")
    contact_phone: Mapped[str] = mapped_column(String(30), default="")
    notes: Mapped[str] = mapped_column(String(200), default="")


class MealPlan(Base):
    __tablename__ = "meal_plan"
    __table_args__ = (UniqueConstraint("on_date", "meal"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    on_date: Mapped[date] = mapped_column(Date)
    meal: Mapped[str] = mapped_column(String(10), default="dinner")
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"))
    servings: Mapped[int] = mapped_column(Integer, default=2)


class ExpiryBatch(Base):
    __tablename__ = "expiry_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    qty: Mapped[float] = mapped_column(Float)
    expiry_date: Mapped[date] = mapped_column(Date)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Boda(Base):
    __tablename__ = "bodas"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    phone: Mapped[str] = mapped_column(String(20))  # E.164
    priority: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Dispatch(Base):
    __tablename__ = "dispatches"
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("drafts.id"), index=True)
    boda_id: Mapped[int] = mapped_column(ForeignKey("bodas.id"))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12), default="calling")  # calling|accepted|declined|no_answer|failed
    twilio_sid: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class PushSub(Base):
    __tablename__ = "push_subs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    endpoint: Mapped[str] = mapped_column(String(500), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)


class Entry(Base):
    """A typed household record. Each module defines its fields and transitions."""
    __tablename__ = "house_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    title: Mapped[str] = mapped_column(String(120))
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    assignee: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    due: Mapped[Optional[date]] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created: Mapped[datetime] = mapped_column(DateTime, default=now)


class VaultFile(Base):
    __tablename__ = "vault_files"
    entry_id: Mapped[int] = mapped_column(ForeignKey("house_entries.id"), primary_key=True)
    mime: Mapped[str] = mapped_column(String(40))
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Operation(Base):
    __tablename__ = "confirmed_operations"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created: Mapped[datetime] = mapped_column(DateTime, default=now)


class Attendance(Base):
    __tablename__="attendance"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff: Mapped[int] = mapped_column(ForeignKey("users.id"),index=True)
    started: Mapped[datetime] = mapped_column(DateTime,default=now)
    ended: Mapped[Optional[datetime]] = mapped_column(DateTime)
    active_user: Mapped[Optional[int]] = mapped_column(unique=True)


class Routine(Base):
    __tablename__="routines"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    place: Mapped[str] = mapped_column(String(100))
    staff: Mapped[int] = mapped_column(ForeignKey("users.id"))
    interval: Mapped[int]
    due: Mapped[date]
    enabled: Mapped[bool] = mapped_column(default=True)


class UtilityEvent(Base):
    """Nairobi wall time. Quantities in kWh or cubic metres. No raw SMS or token."""

    __tablename__ = "utility_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    service: Mapped[str] = mapped_column(String(16), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    units: Mapped[Optional[float]] = mapped_column(Float)
    amount: Mapped[Optional[float]] = mapped_column(Float)
    bill_id: Mapped[Optional[int]] = mapped_column(ForeignKey("bills.id"))
    actor: Mapped[int] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(12), default="manual")
    void: Mapped[bool] = mapped_column(Boolean, default=False)
    fingerprint: Mapped[Optional[str]] = mapped_column(String(64), unique=True)


class Method(Base):
    __tablename__ = "recipe_methods"
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), primary_key=True)
    steps: Mapped[str] = mapped_column(String(5000), default="")
    cue: Mapped[str] = mapped_column(String(500), default="")
    extras: Mapped[str] = mapped_column(String(1000), default="")
    minutes: Mapped[int] = mapped_column(default=0)
    origin: Mapped[str] = mapped_column(String(24), default="Household")
    parent: Mapped[Optional[int]] = mapped_column(ForeignKey("recipes.id"))
    author: Mapped[int] = mapped_column(ForeignKey("users.id"))


class ForecastIssue(Base):
    """Frozen next-period projections, one batch per Nairobi day and household."""
    __tablename__ = "forecast_issues"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    created: Mapped[datetime] = mapped_column(DateTime, default=now)
    estimates: Mapped[dict] = mapped_column(JSON)
