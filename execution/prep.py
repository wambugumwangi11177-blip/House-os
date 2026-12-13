from datetime import date
from sqlalchemy import select
from app.models import Item, Recipe


def _stock(s) -> dict:
    return {
        i.name.lower(): i
        for i in s.scalars(select(Item).where(Item.category == "food"))
    }


def plan(s, picks: list[dict]) -> dict:
    stock, need = _stock(s), {}
    for p in picks:
        r = s.get(Recipe, p["recipe_id"])
        if not r:
            raise ValueError(f"recipe {p['recipe_id']} not found")
        scale = float(p.get("servings") or r.servings) / r.servings
        for ing in r.ingredients:
            need[ing["item"]] = need.get(ing["item"], 0) + ing["qty"] * scale
    rows = []
    for name, q in sorted(need.items()):
        it = stock.get(name)
        have = it.qty if it else 0
        rows.append(
            {
                "item": name,
                "need": round(q, 4),
                "have": have,
                "short": round(max(q - have, 0), 4),
                "unit": it.unit if it else "",
            }
        )
    return {"needs": rows, "missing": [r for r in rows if r["short"] > 0]}


def can_cook(s) -> list[Recipe]:
    stock = _stock(s)
    out = []
    for r in s.scalars(select(Recipe)):
        if r.ingredients and all(
            stock.get(i["item"])
            and (
                not stock[i["item"]].expiry_date
                or stock[i["item"]].expiry_date >= date.today()
            )
            and stock[i["item"]].qty >= i["qty"]
            for i in r.ingredients
        ):
            out.append(r)
    return out
