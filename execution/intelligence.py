"""Local intent inference and empirical seven-day demand distributions."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from math import log
from random import Random
import re
from sqlalchemy import select
from app.models import Item, Movement

# Multinomial naive Bayes with add-one smoothing and equal class priors.
_CORPUS = {
    "finance": "budget cost spend spent spending expenses paid money purchases costs total pesa matumizi gharama bajeti",
    "stock": "forecast run running out last shortage shortages low restock buy shopping risk stock enough days nunua baki akiba",
    "agenda": "agenda schedule calendar upcoming appointments dates events visits guests today kesho ratiba wageni",
    "food": "meal meals dinner recipe cook cooking food prepare eat breakfast lunch chakula pika kupika",
    "expiry": "expiry expire expiration expiring spoil spoiled spoiling waste soonest kuharibika inaisha",
    "bills": "bill bills payments payment upcoming due overdue rent utilities bili lipa",
    "work": "chore chores tasks cleaning clean done progress kazi usafi",
    "vendors": "supplier suppliers cheapest quotes vendors prices procurement compare bei nafuu",
}
_COUNTS = {k: Counter(words.split()) for k, words in _CORPUS.items()}
_VOCAB = set().union(*_COUNTS.values())


def classify(q):
    words = [w for w in re.findall(r"\w+", q.casefold()) if w in _VOCAB]
    if not words:
        return None
    scores = {
        k: sum(log((c[w] + 1) / (sum(c.values()) + len(_VOCAB))) for w in words)
        for k, c in _COUNTS.items()
    }
    return max(scores, key=scores.get)


def forecast(db, rng=None):
    rng = rng or Random()
    zone = ZoneInfo("Africa/Nairobi")
    today = datetime.now(zone).date()
    end = (
        datetime.combine(today, datetime.min.time(), tzinfo=zone)
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
    )
    by_item = defaultdict(Counter)
    for item_id, ts, delta in db.execute(
        select(Movement.item_id, Movement.ts, Movement.delta).where(
            Movement.reason == "use",
            Movement.ts >= end - timedelta(days=28),
            Movement.ts < end,
        )
    ):
        by_item[item_id][
            (today - ts.replace(tzinfo=timezone.utc).astimezone(zone).date()).days
        ] += max(0, -delta)
    out = []
    for it in db.scalars(select(Item).order_by(Item.id).limit(300)):
        days = by_item.get(it.id)
        if not days or max(days) < 7 or len(days) < 3:
            continue
        history = [days[j] for j in range(1, max(days) + 1)]
        samples = sorted(sum(rng.choices(history, k=7)) for _ in range(400))
        out.append(
            dict(
                name=it.name,
                unit=it.unit,
                days=len(history),
                observations=len(days),
                qty=it.qty,
                risk=round(
                    100 * sum(x > it.qty + 1e-8 for x in samples) / len(samples)
                ),
                median=round(samples[199], 2),
                upper=round(samples[359], 2),
            )
        )
    return sorted(out, key=lambda x: -x["risk"])
