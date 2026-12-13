import math
from datetime import date, timedelta
from sqlalchemy import select
from app.models import Item, MealPlan, Recipe
from execution import expiry, prep, settings


def suggest(s, start: date, days: int = 7, meal: str = "dinner") -> list[dict]:
    """Greedy, deterministic. Prefers recipes that are cookable now and use expiring items; avoids repeats.
    Simulates stock consumption across the week so day 5 doesn't assume day 1's rice is still there."""
    from execution.steward import habits

    counts = habits(s)
    recipes = [
        r
        for r in s.scalars(select(Recipe).order_by(Recipe.name))
        if r.ingredients and settings.get(s, "taste_" + str(r.id)) != "avoid"
    ]
    bonus = {
        r.id: (1 if settings.get(s, "taste_" + str(r.id)) == "favorite" else 0)
        + min(counts.get(r.name, 0) / 10, 0.8)
        for r in recipes
    }
    if not recipes:
        return []
    foods = {
        i.name.lower(): i
        for i in s.scalars(select(Item).where(Item.category == "food"))
    }
    sim = {name: i.qty for name, i in foods.items()}
    exp = {i.name.lower() for i in expiry.expiring(s, 5)}
    size = settings.get_float(s, "household_size")
    out, recent = [], []
    for n in range(days):
        for name, item in foods.items():
            if item.expiry_date and item.expiry_date < start + timedelta(days=n):
                sim[name] = 0

        def score(r):
            sc = 0
            for ing in r.ingredients:
                have = sim.get(ing["item"], 0)
                sc += 2 if ing["item"] in exp and have > 0 else 0
                sc += (
                    1 if have >= ing["qty"] * (size or r.servings) / r.servings else -1
                )
            return sc + bonus[r.id] - (5 if r.id in recent[-3:] else 0)

        best = max(recipes, key=lambda r: (score(r), r.name))
        servings = int(size) if size else best.servings
        scale = servings / best.servings
        for ing in best.ingredients:
            sim[ing["item"]] = max(0, sim.get(ing["item"], 0) - ing["qty"] * scale)
        recent.append(best.id)
        out.append(
            {
                "date": (start + timedelta(days=n)).isoformat(),
                "meal": meal,
                "recipe_id": best.id,
                "name": best.name,
                "servings": servings,
            }
        )
    return out


def saved(s, start: date, days: int = 7) -> list[MealPlan]:
    end = start + timedelta(days=days - 1)
    return list(
        s.scalars(
            select(MealPlan)
            .where(MealPlan.on_date >= start, MealPlan.on_date <= end)
            .order_by(MealPlan.on_date, MealPlan.meal)
        )
    )


def shortfall_lines(s, plan: dict, reason: str = "meal plan") -> list[dict]:
    stock = {i.name.lower(): i for i in s.scalars(select(Item))}
    lines = []
    for r in plan["missing"]:
        it = stock.get(r["item"])
        if it:
            lines.append(
                {
                    "item_id": it.id,
                    "name": it.name,
                    "unit": it.unit,
                    "qty": math.ceil(r["short"] * 10) / 10,
                    "reason": reason,
                    "source": "plan",
                }
            )
    return lines


def plan_for_entries(s, entries) -> dict:
    return prep.plan(
        s, [{"recipe_id": e.recipe_id, "servings": e.servings} for e in entries]
    )
