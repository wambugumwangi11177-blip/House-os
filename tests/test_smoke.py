from fastapi.testclient import TestClient
from app.main import app


def test_full_flow():
    with TestClient(app) as c:
        tok = lambda n, p: {"Authorization": "Bearer " + c.post("/api/login", json={"name": n, "pin": p}).json()["token"]}
        ho, hh = tok("Owner", "1111"), tok("Helper", "2222")
        assert c.post("/api/login", json={"name": "Owner", "pin": "bad"}).status_code == 401
        items = c.get("/api/items", headers=hh).json()
        milk = next(i for i in items if i["name"] == "Milk")
        # cannot use more than in stock
        assert c.post("/api/movements", json={"item_id": milk["id"], "qty": 999, "reason": "use"}, headers=hh).status_code == 422
        # use all milk -> reorder draft
        assert c.post("/api/movements", json={"item_id": milk["id"], "qty": milk["qty"], "reason": "use"}, headers=hh).status_code == 200
        d = c.post("/api/drafts/refresh", headers=ho).json()
        assert any(l["name"] == "Milk" for l in d["payload"]["lines"])
        # helper cannot approve; owner can
        assert c.post(f"/api/drafts/{d['id']}/approve", headers=hh).status_code == 403
        assert c.post(f"/api/drafts/{d['id']}/approve", headers=ho).status_code == 200
        # helper receives -> stock back up
        assert c.post(f"/api/drafts/{d['id']}/receive", json={}, headers=hh).status_code == 200
        assert next(i for i in c.get("/api/items", headers=hh).json() if i["name"] == "Milk")["qty"] > 0
        # recipes: unknown ingredient rejected, known accepted, prep works
        assert c.post("/api/recipes", json={"name": "X", "servings": 2, "ingredients": [{"item": "unicorn", "qty": 1}]}, headers=ho).status_code == 422
        rid = next(r["id"] for r in c.get("/api/recipes", headers=ho).json() if r["name"] == "Egg fried rice")
        p = c.post("/api/prep", json={"picks": [{"recipe_id": rid, "servings": 4}]}, headers=hh).json()
        assert p["needs"]
        # ask dashboard: owner only, works without API key
        assert c.post("/api/ask", json={"question": "status?"}, headers=hh).status_code == 403
        assert "answer" in c.post("/api/ask", json={"question": "status?"}, headers=ho).json()
        assert c.get("/").status_code == 200


def test_validator_blocks_bad_llm_actions():
    from app.db import SessionLocal
    from execution import validator
    with TestClient(app):
        with SessionLocal() as s:
            staged, rejected = validator.stage(s, [
                {"type": "add_to_order", "item": "Rice", "qty": 2},
                {"type": "add_to_order", "item": "Rice", "qty": 9999},
                {"type": "delete_everything"},
                {"type": "add_to_order", "item": "Ghost", "qty": 1}])
            assert len(staged) == 1 and len(rejected) == 3


def _login(c, n, p):
    return {"Authorization": "Bearer " + c.post("/api/login", json={"name": n, "pin": p}).json()["token"]}


def test_home_features():
    import base64
    from datetime import date, timedelta
    with TestClient(app) as c:
        ho, hh = _login(c, "Owner", "1111"), _login(c, "Helper", "2222")
        # bills: owner only, paying advances due date
        assert c.get("/api/bills", headers=hh).status_code == 403
        due = date.today() + timedelta(days=2)
        b = c.post("/api/bills", json={"name": "KPLC", "amount": 3500, "frequency": "monthly", "next_due": due.isoformat()}, headers=ho).json()
        assert c.get("/api/dashboard", headers=ho).json()["bills_due"]
        assert "bills_due" not in c.get("/api/dashboard", headers=hh).json()
        paid = c.post(f"/api/bills/{b['id']}/pay", json={}, headers=ho).json()
        assert paid["next_due"] > due.isoformat()
        # chores: photo required, once per day
        ch = c.post("/api/chores", json={"name": "Wipe kitchen", "frequency": "daily", "needs_photo": True}, headers=ho).json()
        assert c.post(f"/api/chores/{ch['id']}/done", json={}, headers=hh).status_code == 422
        png = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 50).decode()
        pid = c.post("/api/photos", json={"data_url": "data:image/jpeg;base64," + png}, headers=hh).json()["id"]
        assert c.post("/api/photos", json={"data_url": "data:image/jpeg;base64," + base64.b64encode(b"notanimage").decode()}, headers=hh).status_code == 422
        assert c.post(f"/api/chores/{ch['id']}/done", json={"photo_id": pid}, headers=hh).status_code == 200
        assert c.post(f"/api/chores/{ch['id']}/done", json={"photo_id": pid}, headers=hh).status_code == 200  # idempotent
        today = c.get("/api/chores/today", headers=ho).json()
        row = next(x for x in today if x["name"] == "Wipe kitchen")
        assert row["done"] and row["done_by"] == "Helper"
        assert c.get(row["photo_url"]).status_code == 200
        assert c.get(f"/api/photos/{pid}?t=forged").status_code == 403
        assert c.get("/api/chores/report", headers=ho).json()["rate"] is not None
        # appliances: alerts for overdue service
        c.post("/api/appliances", json={"name": "Fridge", "service_interval_days": 30,
                                        "last_service": (date.today() - timedelta(days=60)).isoformat(), "contact_phone": "0712<script>"}, headers=ho)
        al = c.get("/api/appliances/alerts", headers=hh).json()
        assert any(a["appliance"] == "Fridge" and a["overdue"] for a in al)
        assert "<" not in c.get("/api/appliances", headers=hh).json()[0]["contact_phone"]
        # budget: restock with price counts toward spend; order estimate uses last price
        rice = next(i for i in c.get("/api/items", headers=hh).json() if i["name"] == "Rice")
        assert c.post("/api/movements", json={"item_id": rice["id"], "qty": 2, "reason": "restock", "unit_price": 200}, headers=hh).status_code == 200
        assert c.put("/api/settings", json={"weekly_budget": 5000, "household_size": 4}, headers=ho).json()["spent_7d"] == 400
        assert c.put("/api/settings", json={"weekly_budget": 1}, headers=hh).status_code == 403
        # history shows who did what
        hist = c.get("/api/history", headers=ho).json()
        assert hist and "by" in hist[0] and c.get("/api/history", headers=hh).status_code == 403
        # meals: suggest -> save -> shortfall into order draft
        start = date.today().isoformat()
        sug = c.post("/api/meals/suggest", json={"start": start, "days": 3}, headers=ho).json()
        assert len(sug) == 3 and all(s["servings"] == 4 for s in sug)
        entries = [{"on_date": s["date"], "meal": s["meal"], "recipe_id": s["recipe_id"], "servings": 40} for s in sug[:1]]
        assert c.put("/api/meals", json={"entries": entries}, headers=ho).status_code == 200
        assert c.get("/api/meals", headers=hh).json()
        added = c.post("/api/meals/to-order", json={"start": start, "days": 3}, headers=ho).json()
        assert added["added"] >= 1
        d = c.post("/api/drafts/refresh", headers=ho).json()
        assert any(l.get("source") == "plan" for l in d["payload"]["lines"])  # plan lines survive refresh
        assert "est_total" in d
        # guests mode
        rid = c.get("/api/recipes", headers=ho).json()[0]["id"]
        g = c.post("/api/guests", json={"people": 30, "recipe_ids": [rid], "add_to_order": False}, headers=ho).json()
        assert g["plan"]["missing"] and g["added"] == 0
        assert c.post("/api/guests", json={"people": 0, "recipe_ids": [rid]}, headers=ho).status_code == 422
        # ask snapshot works with new data
        assert "answer" in c.post("/api/ask", json={"question": "what's due?"}, headers=ho).json()


def test_private_setup_and_access(monkeypatch):
    import hashlib
    from app.db import SessionLocal
    from app.models import User, Setting
    from sqlalchemy import select
    from app.auth import hash_pin
    code = "test-only-activation"
    monkeypatch.setenv("OWNER_SETUP_SHA256", hashlib.sha256(code.encode()).hexdigest())
    with TestClient(app) as c:
        def auth(result):
            return {"Authorization": "Bearer " + result.json()["token"]}
        helper = auth(c.post("/api/login", json={"name": "Helper", "pin": "2222"}))
        data = {"code": code, "pin": "123456"}
        assert c.post("/api/activate", json={**data, "code": "other"}).status_code == 403
        try:
            owner = auth(c.post("/api/activate", json=data))
            assert c.post("/api/activate", json=data).status_code == 409
            change = {"current": data["pin"], "pin": "345678", "role": "helper"}
            assert c.post("/api/access", headers=helper, json=change).status_code == 403
            assert c.post("/api/access", headers=owner, json=change).status_code == 200
            assert c.get("/api/dashboard", headers=helper).status_code == 401
            assert c.post("/api/login", json={"name": "Helper", "pin": change["pin"]}).status_code == 200
        finally:
            with SessionLocal() as db:
                for user in db.scalars(select(User)):
                    user.pin_hash = hash_pin("1111" if user.role == "owner" else "2222")
                row = db.get(Setting, "owner_setup_used")
                if row:
                    db.delete(row)
                db.commit()
