"""Gatekeeper for anything the LLM proposes. LLM output never touches stock; it only becomes a draft."""
import math
from sqlalchemy import func, select
from app.models import Draft, Item

MAX_MULT = 5  # reject order qty above 5x (par + reorder qty)


class Rejected(Exception):
    pass


def _item(s, name):
    return s.scalar(select(Item).where(func.lower(Item.name) == str(name).strip().lower()))


def validate(s, a: dict) -> dict:
    t = a.get("type")
    if t == "add_to_order":
        item = _item(s, a.get("item", ""))
        if not item:
            raise Rejected(f"unknown item: {a.get('item')}")
        q = float(a.get("qty", 0))
        if not math.isfinite(q) or q <= 0 or q > max(item.par_level + item.reorder_qty, 1) * MAX_MULT:
            raise Rejected(f"qty {q:g} out of range for {item.name}")
        return {"type": t, "item_id": item.id, "name": item.name, "unit": item.unit, "qty": q,
                "reason": str(a.get("reason", "suggested by assistant"))[:120]}
    if t == "add_recipe":
        name = str(a.get("name", "")).strip()
        servings = int(a.get("servings", 0))
        ings = a.get("ingredients") or []
        if not name or len(name)>100 or not 1 <= servings <= 50 or not isinstance(ings,list) or not 1<=len(ings)<=50:
            raise Rejected("recipe needs a name, servings 1-50, and ingredients")
        out, unknown = [], []
        for i in ings:
            it = _item(s, i.get("item", ""))
            q = float(i.get("qty", 0))
            if not it or it.category!="food":
                unknown.append(str(i.get("item")))
            elif not math.isfinite(q) or q <= 0 or q>100000 or any(x["item"]==it.name.lower() for x in out):
                raise Rejected(f"bad qty for {it.name}")
            else:
                out.append({"item": it.name.lower(), "qty": q})
        if unknown:
            raise Rejected("add these items to stock first: " + ", ".join(unknown))
        return {"type": t, "name": name, "servings": servings, "ingredients": out}
    raise Rejected("action type not allowed")


def _merge_order_line(s, v: dict):
    line = {k: v[k] for k in ("item_id", "name", "unit", "qty", "reason")} | {"source": "llm"}
    d = s.scalar(select(Draft).where(Draft.kind == "order", Draft.status == "draft"))
    if d is None:
        s.add(Draft(kind="order", source="llm", payload={"lines": [line]}))
        return
    lines = [l for l in d.payload.get("lines", []) if l["item_id"] != line["item_id"]] + [line]
    d.payload = {"lines": lines}


def stage(s, actions: list) -> tuple[list, list]:
    staged, rejected = [], []
    for a in (actions or [])[:10]:
        try:
            v = validate(s, a)
        except (Rejected, ValueError, TypeError, AttributeError,OverflowError) as e:
            rejected.append({"action": a, "why": str(e)})
            continue
        if v["type"] == "add_to_order":
            _merge_order_line(s, v)
        else:
            s.add(Draft(kind="recipe", source="llm", payload={k: v[k] for k in ("name", "servings", "ingredients")}))
        staged.append({"type": v["type"], "name": v.get("name")})
    return staged, rejected
