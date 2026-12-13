from datetime import date, timedelta
from sqlalchemy import select
from app.models import Appliance


def service_due(a: Appliance) -> date | None:
    base = a.last_service or a.purchase_date
    if not a.service_interval_days or not base:
        return None
    return base + timedelta(days=a.service_interval_days)


def alerts(s, within_days: int = 30) -> list[dict]:
    today, cutoff, out = date.today(), date.today() + timedelta(days=within_days), []
    for a in s.scalars(select(Appliance).order_by(Appliance.name)):
        sd = service_due(a)
        if sd and sd <= cutoff:
            out.append({"appliance": a.name, "type": "service", "date": sd.isoformat(), "overdue": sd < today})
        if a.warranty_until and today <= a.warranty_until <= cutoff:
            out.append({"appliance": a.name, "type": "warranty ends", "date": a.warranty_until.isoformat(), "overdue": False})
    return sorted(out, key=lambda x: x["date"])
