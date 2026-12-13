"""Walk-forward validation and immutable prospective consumption forecasts."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta, time, timezone
from itertools import accumulate
from statistics import median
from sqlalchemy import select, delete
from app.db import now
from app.models import ForecastIssue, Movement, Item
from execution.steward import local, ZONE

HORIZONS = (7, 30, 90)
DAY = timedelta(days=1)
WINDOWS = (28, 14, 56)
NAMES = ("4-week rate", "2-week rate", "8-week rate", "Typical week")


def inputs(db, today):
    from app.utilities import summarize

    start = today - 730 * DAY
    first = (
        datetime.combine(start, time.min, ZONE)
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
    )
    stock = defaultdict(Counter)
    for key, at, delta in db.execute(
        select(Movement.item_id, Movement.ts, Movement.delta).where(
            Movement.reason == "use", Movement.ts >= first
        )
    ):
        day = local(at)
        if day < today and delta < 0:
            stock[key][day] += -delta
    for it in db.scalars(select(Item).order_by(Item.name)):
        h = stock[it.id]
        count = (today - min(h)).days if h else 0
        points = [
            datetime.combine(today - n * DAY, time.min) for n in range(count, -1, -1)
        ]
        values = [h[t.date()] for t in points[:-1]]
        yield ("i" + str(it.id), it.name, it.unit, points, values, False)
    for service in ("electricity", "water"):
        intervals = summarize(db, service, interval_limit=5000)["intervals"]
        points = [datetime.fromisoformat(x["start"]) for x in intervals]
        if points:
            points.append(datetime.fromisoformat(intervals[-1]["end"]))
        yield (
            service,
            service.title(),
            "kWh" if service == "electricity" else "m³",
            points,
            [x["used"] for x in intervals],
            True,
        )


def candidates(times, cum, i):
    """Rates use only complete intervals ending at or before boundary i."""
    estimates = []
    for window in WINDOWS:
        j = max(0, bisect_right(times, times[i] - DAY * window, 0, i) - 1)
        estimates.append((cum[i] - cum[j]) / ((times[i] - times[j]) / DAY))
    # Robust weekly rate only when the boundaries really are about a week apart.
    weeks = []
    end = i
    for _ in range(8):
        j = near(times, times[end] - 7 * DAY, 0, end)
        if j is None or abs((times[end] - times[j]) / DAY - 7) > 0.5:
            break
        weeks.append((cum[end] - cum[j]) / ((times[end] - times[j]) / DAY))
        end = j
    estimates.append(median(weeks) if len(weeks) >= 4 else estimates[0])
    return estimates


def near(ts, target, start, stop):
    i = bisect_left(ts, target, start, stop)
    return min(
        (j for j in (i - 1, i) if start <= j < stop),
        key=lambda j: abs(ts[j] - target),
        default=None,
    )


def winner(errors):
    # Select only from previous completed tests. Keep the baseline on small gains.
    if len(errors) < 3:
        return 0
    scores = list(map(sum, zip(*errors[-8:])))
    best = min(range(len(scores)), key=scores.__getitem__)
    return best if scores[best] < 0.95 * scores[0] else 0


def score(rows):
    if not rows:
        return None
    total = sum(x[2] for x in rows)
    absolute = sum(abs(x[1] - x[2]) for x in rows)
    baseline = sum(abs(x[3] - x[2]) for x in rows)
    return dict(
        n=len(rows),
        mae=round(absolute / len(rows), 4),
        bias=round(sum(x[1] - x[2] for x in rows) / len(rows), 4),
        error=round(100 * absolute / total, 1) if total else None,
        baseline=round(100 * baseline / total, 1) if total else None,
        recent=[
            dict(end=str(t.date()), predicted=round(p, 4), actual=round(a, 4))
            for t, p, a, _ in rows[-5:][::-1]
        ],
    )


def evaluate(times, values, h, meter=False):
    if not values or times[-1] - times[0] < 28 * DAY:
        return None
    cum = list(accumulate(values, initial=0))
    pairs = []
    end = len(values)
    # Disjoint windows. Never split a long reading over a train/test boundary.
    while end > 0 and len(pairs) < 24:
        j = near(times, times[end] - h * DAY, 0, end)
        if j is None or times[j] - times[0] < 28 * DAY:
            break
        if abs((times[end] - times[j]) / DAY - h) > min(0.5, h * 0.05):
            end -= 1
            continue
        pairs.append((j, end))
        end = j
    losses = []
    rows = []
    for j, end in reversed(pairs):
        if not meter and (
            sum(v > 0 for v in values[max(0, j - 56) : j]) < 4
            or not any(values[j - 14 : j])
        ):
            continue
        estimates = [v * h for v in candidates(times, cum, j)]
        actual = cum[end] - cum[j]
        rows.append((times[end], estimates[winner(losses)], actual, estimates[0]))
        losses.append([abs(p - actual) for p in estimates])
    rates = candidates(times, cum, len(values))
    idx = winner(losses)
    return dict(
        predicted=round(h * rates[idx], 4),
        base=round(h * rates[0], 4),
        method=NAMES[idx],
        replay=score(rows),
    )


def snapshot(db):
    """Forecast tomorrow onward before that period starts. Never backfill past issues."""
    today = local(now())
    if db.get(ForecastIssue, today):
        return
    data = {}
    for key, name, unit, times, values, meter in inputs(db, today):
        if not ready(today, times, values, meter):
            continue
        for h in HORIZONS:
            pred = evaluate(times, values, h, meter)
            if pred:
                data[f"{key}/{h}"] = [
                    unit,
                    pred["predicted"],
                    pred["base"],
                    pred["method"],
                ]
    db.add(ForecastIssue(day=today, estimates=data))
    db.execute(delete(ForecastIssue).where(ForecastIssue.day < today - 730 * DAY))


def ready(today, times, values, meter):
    if not values or times[-1] - times[0] < 28 * DAY:
        return False
    if meter:
        return 0 <= (today - times[-1].date()).days <= 7
    return sum(x > 0 for x in values[-56:]) >= 4 and any(values[-14:])


def recorded(issues, key, unit, times, values, h):
    rows = []
    last = None
    cum = list(accumulate(values, initial=0))
    for issue in issues:
        entry = issue.estimates.get(f"{key}/{h}")
        if not entry or entry[0] != unit:
            continue
        target = datetime.combine(issue.day + DAY, time.min)
        if last and target < last:
            continue
        # Both endpoints must be observed on their intended Nairobi dates.
        i = bisect_left(times, target)
        j = bisect_left(times, target + h * DAY)
        if (
            j >= len(times)
            or times[i].date() != target.date()
            or times[j].date() != (target + h * DAY).date()
        ):
            continue
        if abs((times[j] - times[i]) / DAY - h) > min(0.5, h * 0.05):
            continue
        rows.append((times[j], entry[1], cum[j] - cum[i], entry[2]))
        last = target + h * DAY
    return score(rows)


def report(db, h):
    today = local(now())
    issues = list(
        db.scalars(
            select(ForecastIssue)
            .where(ForecastIssue.day >= today - 730 * DAY)
            .order_by(ForecastIssue.day)
        )
    )
    rows = []
    for key, name, unit, times, values, meter in inputs(db, today):
        valid = ready(today, times, values, meter)
        pred = evaluate(times, values, h, meter) if valid else None
        live = recorded(issues, key, unit, times, values, h)
        pending = next(
            (
                str(x.day + (h + 1) * DAY)
                for x in issues
                if x.day + (h + 1) * DAY > today and f"{key}/{h}" in x.estimates
            ),
            None,
        )
        rows.append(
            dict(
                key=key,
                name=name,
                unit=unit,
                meter=meter,
                logged=len(values) if meter else sum(x > 0 for x in values),
                days=round((times[-1] - times[0]) / DAY, 1) if values else 0,
                estimate=pred,
                live=live,
                pending=pending,
            )
        )
    return dict(days=h, demo=bool(db.info.get("demo")), items=rows)
