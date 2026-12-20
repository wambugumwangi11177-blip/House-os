import math
from sqlalchemy import select
from app.models import Draft, Item
from execution.usage import burn_rate, days_of_cover


def build_order_lines(s, cover_target_days: int = 7) -> list[dict]:
    lines = []
    for item in s.scalars(select(Item).order_by(Item.name)):
        rate = burn_rate(s, item.id)
        cover = days_of_cover(item.qty, rate)
        below = item.par_level > 0 and item.qty <= item.par_level
        running_out = cover is not None and cover <= item.lead_time_days + 1
        if not (below or running_out):
            continue
        target = max(item.par_level + item.reorder_qty, rate * cover_target_days)
        need = math.ceil((target - item.qty) * 10) / 10
        if need <= 0:
            continue
        lines.append({
            "item_id": item.id, "name": item.name, "unit": item.unit, "qty": need,
            "reason": "below par" if below else f"~{cover:.1f} days left", "source": "rules",
        })
    return lines


def upsert_order_draft(s):
    """One open order draft at a time. Rule lines are recomputed; assistant ('llm') and meal-plan ('plan') lines are kept."""
    lines = build_order_lines(s)
    draft = s.scalar(select(Draft).where(Draft.kind == "order", Draft.status == "draft"))
    if draft and draft.source == "user":
        return draft
    by_id = {l["item_id"]: l for l in lines}
    for k in (draft.payload.get("lines", []) if draft else []):
        if k.get("source") in ("llm", "plan"):
            if k["item_id"] in by_id:
                by_id[k["item_id"]] = {**by_id[k["item_id"]], "qty": max(by_id[k["item_id"]]["qty"], k["qty"])}
            else:
                by_id[k["item_id"]] = dict(k)
    all_lines = list(by_id.values())
    if not all_lines:
        if draft:
            s.delete(draft)
        return None
    if draft:
        draft.payload = {"lines": all_lines}
    else:
        draft = Draft(kind="order", source="rules", payload={"lines": all_lines})
        s.add(draft)
    s.flush()
    return draft


def merge_lines(s, lines: list[dict]):
    """Add lines (e.g. meal-plan shortfall) to the open order draft, keeping the larger qty per item."""
    draft = s.scalar(select(Draft).where(Draft.kind == "order", Draft.status == "draft"))
    if draft is None:
        draft = Draft(kind="order", source="rules", payload={"lines": []})
        s.add(draft)
    cur = {l["item_id"]: dict(l) for l in draft.payload.get("lines", [])}
    for l in lines:
        ex = cur.get(l["item_id"])
        if ex:
            ex["qty"] = max(ex["qty"], l["qty"])
        else:
            cur[l["item_id"]] = dict(l)
    draft.payload = {**draft.payload, "lines": list(cur.values())}
    s.flush()
    return draft
