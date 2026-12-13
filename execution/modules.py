"""Shared form definitions, role visibility and record calculations."""

from datetime import date
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException

ROLES = [
    "manager",
    "chef",
    "driver",
    "gardener",
    "nanny",
    "family",
    "contractor",
    "guest",
    "keeper",
]
# key: title, primary field, date label, extra fields, workflow
MODULES = {
    "nutrition": (
        "Nutrition",
        "Meal",
        "Meal date",
        {
            "portions": "Portions|positive",
            "energy": "Total kcal|number",
            "protein": "Total protein in grams|number",
            "allergens": "Allergen notes",
        },
        "reference",
    ),
    "tasks": (
        "Assignments",
        "Task",
        "Due",
        {"place": "Room or property", "staff": "Assigned to|person"},
        "work",
    ),
    "shifts": (
        "Shifts",
        "Shift",
        "Shift date",
        {"staff": "Team member|person", "start": "Start|time", "end": "End|time"},
        "work",
    ),
    "handover": (
        "Handovers",
        "What needs attention?",
        "Follow up",
        {"staff": "Hand over to|person", "place": "Location"},
        "work",
    ),
    "leave": (
        "Leave",
        "Leave request",
        "First day",
        {"until": "Last day|date"},
        "approve",
    ),
    "requests": (
        "Family requests",
        "Request",
        "Needed by",
        {"amount": "Estimate in KES|money"},
        "approve",
    ),
    "incidents": (
        "Issues & repairs",
        "Report",
        "Follow up",
        {"place": "Location", "priority": "Priority|Routine,Urgent"},
        "review",
    ),
    "claims": (
        "Expenses",
        "Expense",
        "Expense date",
        {
            "amount": "Amount in KES|money",
            "category": "Category",
            "ref": "Receipt reference",
        },
        "approve",
    ),
    "advances": (
        "Cash advances",
        "Purpose",
        "Reconcile by",
        {
            "staff": "Team member|person",
            "amount": "Issued in KES|money",
            "returned": "Returned in KES|money",
            "spent": "Receipted amount in KES|money",
        },
        "review",
    ),
    "payroll": (
        "Payroll estimates",
        "Pay period",
        "Pay date",
        {
            "staff": "Team member|person",
            "hours": "Hours|number",
            "rate": "Hourly rate in KES|money",
            "extra": "Allowance in KES|money",
        },
        "approve",
    ),
    "limits": (
        "Monthly budgets",
        "Category",
        "Month",
        {"amount": "Budget in KES|money"},
        "reference",
    ),
    "subscriptions": (
        "Subscriptions",
        "Subscription",
        "Next renewal",
        {"amount": "Monthly equivalent in KES|money"},
        "reference",
    ),
    "vendors": (
        "Vendors",
        "Supplier",
        "Review date",
        {
            "contact": "Contact",
            "deliveries": "Deliveries|integer",
            "late": "Late deliveries|integer",
        },
        "reference",
    ),
    "prices": (
        "Price comparison",
        "Product",
        "Quote date",
        {
            "vendor": "Vendor",
            "unit": "Unit",
            "quantity": "Pack size|positive",
            "amount": "Pack price in KES|money",
            "delivery": "Delivery in KES|money",
            "loss": "Expected waste %|percent",
        },
        "reference",
    ),
    "utilities": (
        "Utilities",
        "Meter or appliance",
        "Reading date",
        {
            "unit": "Measurement|kWh,Litres,kg,Watts",
            "quantity": "Units or watts|number",
            "hours": "Days or total operating hours|positive",
            "rate": "KES per unit or kWh|money",
        },
        "reference",
    ),
    "vehicles": (
        "Vehicle log",
        "Vehicle",
        "Trip date",
        {
            "km": "Distance in km|positive",
            "fuel": "Fuel in litres|positive",
            "amount": "Fuel cost in KES|money",
            "next": "Next service or insurance|date",
        },
        "reference",
    ),
    "assets": (
        "Asset register",
        "Asset",
        "Warranty ends",
        {
            "place": "Room or property",
            "amount": "Value in KES|money",
            "serial": "Reference",
        },
        "reference",
    ),
    "maintenance": (
        "Maintenance",
        "Repair or service",
        "Due",
        {
            "place": "Equipment or room",
            "vendor": "Service provider",
            "amount": "Repair quote in KES|money",
            "replace": "Replacement cost in KES|money",
        },
        "work",
    ),
    "calendar": (
        "Family calendar",
        "Event",
        "When",
        {"place": "Location", "start": "Time|time"},
        "reference",
    ),
    "guests": (
        "Guest visits",
        "Visit",
        "Arrival",
        {
            "people": "Guests|integer",
            "until": "Departure|date",
            "place": "Rooms or venue",
        },
        "reference",
    ),
    "contacts": (
        "Emergency directory",
        "Contact",
        "Review date",
        {"contact": "Phone", "place": "Area", "category": "Service"},
        "reference",
    ),
    "documents": (
        "Documents",
        "Document",
        "Expiry or renewal",
        {"category": "Category", "ref": "Reference"},
        "reference",
    ),
    "memory": (
        "Household memory",
        "Preference or instruction",
        "Review date",
        {
            "category": "Topic|Food,Brands,Routines,Shopping,Other",
            "source": "Confirmed by",
        },
        "reference",
    ),
    "manual": (
        "House guide",
        "Procedure",
        "Review date",
        {"place": "Location"},
        "reference",
    ),
    "properties": (
        "Properties",
        "Property",
        "Review date",
        {"place": "Location", "contact": "Responsible person"},
        "reference",
    ),
    "messages": (
        "Messages",
        "Subject",
        "Follow up",
        {"staff": "Recipient|person"},
        "work",
    ),
    "plans": (
        "Operating plans",
        "Plan",
        "Start",
        {
            "mode": "Mode|Normal,Travel,Guests,Holiday,Budget,Emergency,Employee absence,Moving,Event,New baby,Custom",
            "until": "End|date",
            "people": "People present|integer",
            "amount": "Spending ceiling in KES|money",
        },
        "approve",
    ),
    "counts": (
        "Stock counts",
        "Item",
        "Counted on",
        {"actual": "Physical quantity|number", "expected": "Book quantity|number"},
        "review",
    ),
}
SHARED = {"contacts", "manual"}
PERSONAL = {"leave", "claims", "requests", "incidents", "handover", "messages"}
ASSIGNED = {"tasks", "shifts", "handover", "messages"}
MANAGED = {
    "tasks",
    "shifts",
    "incidents",
    "maintenance",
    "vendors",
    "calendar",
    "guests",
    "handover",
    "manual",
    "contacts",
}


def allowed(u):
    if u.role == "owner":
        return set(MODULES)
    scope = SHARED | PERSONAL | ASSIGNED
    if u.role == "manager":
        scope |= MANAGED
    if u.role in ("nanny", "family"):
        scope |= {"calendar"}
    if u.role == "guest":
        scope = {"requests", "contacts", "messages"}
    return scope


def visible(u, e):
    if e.kind not in allowed(u):
        return False
    return (
        u.role == "owner"
        or (u.role == "manager" and e.kind in MANAGED)
        or e.kind in SHARED | {"calendar"}
        or u.id in (e.actor_id, e.assignee)
    )


def validate(kind, data):
    from datetime import time

    fields = MODULES[kind][3] | {"note": "Notes"}
    out = {}
    for key, spec in fields.items():
        label, _, typ = spec.partition("|")
        v = str(data.get(key, "")).strip()
        if not v and key == "note":
            continue
        try:
            if not v or len(v) > (1200 if key == "note" else 120):
                raise ValueError
            if typ in ("number", "positive", "integer", "percent", "money", "person"):
                n = Decimal(v)
                if (
                    not n.is_finite()
                    or n < 0
                    or n > 1_000_000_000
                    or n.as_tuple().exponent < -4
                ):
                    raise ValueError
                if (
                    typ in ("person", "integer")
                    and n != int(n)
                    or typ == "positive"
                    and n <= 0
                    or typ == "percent"
                    and n >= 100
                ):
                    raise ValueError
                if typ == "money" and n != n.quantize(Decimal(".01")):
                    raise ValueError
                v = int(n) if typ in ("person", "integer") else float(n)
            elif typ == "date":
                v = date.fromisoformat(v).isoformat()
            elif typ == "time":
                v = time.fromisoformat(v).strftime("%H:%M")
            elif "," in typ and v not in typ.split(","):
                raise ValueError
            out[key] = v
        except (InvalidOperation, ValueError, OverflowError):
            raise HTTPException(422, "Check " + label)
    if kind == "vendors" and out["late"] > out["deliveries"]:
        raise HTTPException(422, "Late deliveries exceed all deliveries")
    return out


def calculation(k, d):
    if k == "nutrition":
        return {
            "kcal per portion": round(d["energy"] / d["portions"], 1),
            "Protein g per portion": round(d["protein"] / d["portions"], 1),
        }
    if k == "prices":
        return {
            "KES per usable " + d["unit"]: round(
                (d["amount"] + d["delivery"]) / (d["quantity"] * (1 - d["loss"] / 100)),
                2,
            )
        }
    if k == "payroll":
        return {"Estimated gross KES": round(d["hours"] * d["rate"] + d["extra"], 2)}
    if k == "advances":
        return {"Unreconciled KES": round(d["amount"] - d["returned"] - d["spent"], 2)}
    if k == "utilities":
        if d["unit"] == "Watts":
            units = d["quantity"] * d["hours"] / 1000
            return {
                "kWh": round(units, 3),
                "Estimated KES": round(units * d["rate"], 2),
            }
        return {
            "Units per day": round(d["quantity"] / d["hours"], 2),
            "Estimated KES": round(d["quantity"] * d["rate"], 2),
        }
    if k == "vehicles":
        return {
            "km per litre": round(d["km"] / d["fuel"], 2),
            "KES per km": round(d["amount"] / d["km"], 2),
        }
    if k == "vendors" and d["deliveries"]:
        return {"On time %": round((1 - d["late"] / d["deliveries"]) * 100, 1)}
    if k == "maintenance" and d["replace"]:
        return {
            "Repair as % of replacement": round(100 * d["amount"] / d["replace"], 1)
        }
    if k == "counts":
        return {"Difference": round(d["actual"] - d["expected"], 4)}
    return {}
