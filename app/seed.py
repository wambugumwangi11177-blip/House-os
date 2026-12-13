import os
from datetime import date, timedelta
from sqlalchemy import func, select
from app.auth import hash_pin
from app.models import Item, Recipe, User
from execution import batches


def seed(s):
    if s.scalar(select(func.count()).select_from(User)) == 0:
        s.add(User(name="Owner", role="owner", pin_hash=hash_pin(os.getenv("OWNER_PIN", "1234"))))
        s.add(User(name="Helper", role="helper", pin_hash=hash_pin(os.getenv("HELPER_PIN", "0000"))))
    if os.getenv("SEED_DEMO") == "1" and s.scalar(select(func.count()).select_from(Item)) == 0:
        soon = date.today() + timedelta(days=2)
        demo = [
            ("Rice", "food", "kg", 3, 1, 2, 2, None),
            ("Milk", "food", "L", 2, 1, 2, 1, soon),
            ("Eggs", "food", "pcs", 12, 6, 12, 1, None),
            ("Cooking oil", "food", "L", 1, 0.5, 2, 2, None),
            ("Dish soap", "soap", "bottles", 1, 1, 2, 2, None),
            ("Toilet paper", "supplies", "rolls", 8, 4, 12, 2, None),
        ]
        for n, c, u, q, p, r, l, e in demo:
            it = Item(name=n, category=c, unit=u, qty=q, par_level=p, reorder_qty=r, lead_time_days=l)
            s.add(it)
            if e:
                s.flush()
                batches.add(s, it, q, e)
                batches.sync(s, it)
        s.add(Recipe(name="Egg fried rice", servings=2, ingredients=[
            {"item": "rice", "qty": 0.4}, {"item": "eggs", "qty": 4}, {"item": "cooking oil", "qty": 0.05}]))
