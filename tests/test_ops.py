from datetime import date, timedelta
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator
from app.main import app
from execution import dialer, notify


class FakeDialer:
    def __init__(self):
        self.calls, self.texts = [], []

    def configured(self):
        return True

    def call(self, to, url, status_url):
        self.calls.append((to, url))
        return f"CA{len(self.calls)}"

    def sms(self, to, body):
        self.texts.append((to, body))
        return "SM1"


def _login(c, n, p):
    return {"Authorization": "Bearer " + c.post("/api/login", json={"name": n, "pin": p}).json()["token"]}


def _tw(c, path, params, good=True):
    sig = RequestValidator("tok").compute_signature("https://house.test" + path, params) if good else "bad"
    return c.post(path, data=params, headers={"X-Twilio-Signature": sig})


def _dispatch_id(call):  # id from the voice URL
    return int(call[1].rsplit("/", 1)[1])


def _new_order(c, ho, name):
    c.post("/api/items", json={"name": name, "qty": 0, "par_level": 5, "reorder_qty": 5, "unit": "pcs"}, headers=ho)
    return c.post("/api/drafts/refresh", headers=ho).json()


def test_expiry_batches_fefo():
    with TestClient(app) as c:
        ho, hh = _login(c, "Owner", "1111"), _login(c, "Helper", "2222")
        it = c.post("/api/items", json={"name": "Yoghurt", "qty": 0, "unit": "pcs"}, headers=ho).json()
        d3, d10 = [(date.today() + timedelta(days=n)).isoformat() for n in (3, 10)]
        mv = lambda **k: c.post("/api/movements", json={"item_id": it["id"], **k}, headers=hh)
        assert mv(qty=2, reason="restock", expiry_date=d3).status_code == 200
        assert mv(qty=3, reason="restock", expiry_date=d10).status_code == 200
        assert mv(qty=1, reason="restock", expiry_date="2000-01-01").status_code == 422  # past expiry rejected
        mv(qty=3, reason="use")  # FEFO: drains the d3 batch, then 1 from d10
        row = next(i for i in c.get("/api/items", headers=hh).json() if i["name"] == "Yoghurt")
        assert row["qty"] == 2 and row["batches"] == [{"qty": 2, "expiry_date": d10}] and row["expiry_date"] == d10
        mv(qty=2, reason="use")
        row = next(i for i in c.get("/api/items", headers=hh).json() if i["name"] == "Yoghurt")
        assert row["batches"] == [] and row["expiry_date"] is None
        # undated stock is consumed after dated batches
        it2 = c.post("/api/items", json={"name": "Juice", "qty": 3, "unit": "L"}, headers=ho).json()
        c.post("/api/movements", json={"item_id": it2["id"], "qty": 2, "reason": "restock", "expiry_date": d3}, headers=hh)
        c.post("/api/movements", json={"item_id": it2["id"], "qty": 4, "reason": "use"}, headers=hh)
        row = next(i for i in c.get("/api/items", headers=hh).json() if i["name"] == "Juice")
        assert row["qty"] == 1 and row["batches"] == []
        # expired stock shows on dashboard and can be discarded (logged as waste)
        c.post("/api/items", json={"name": "Old milk", "qty": 2, "unit": "L", "expiry_date": "2020-01-01"}, headers=ho).json()
        exp = next(e for e in c.get("/api/dashboard", headers=hh).json()["expiring"] if e["name"] == "Old milk")
        assert exp["expired"] and exp["qty"] == 2
        assert c.post(f"/api/batches/{exp['batch_id']}/discard", headers=hh).json()["qty"] == 0
        assert not any(e["name"] == "Old milk" for e in c.get("/api/dashboard", headers=hh).json()["expiring"])
        assert any(h["item"] == "Old milk" and h["reason"] == "waste" for h in c.get("/api/history", headers=ho).json())


def test_boda_dispatch_flow():
    fake = FakeDialer()
    dialer.DIALER = fake
    with TestClient(app) as c:
        ho, hh = _login(c, "Owner", "1111"), _login(c, "Helper", "2222")
        d = _new_order(c, ho, "Charcoal")
        # not ready yet: no settings, no bodas
        r = c.post(f"/api/drafts/{d['id']}/approve", json={"fulfilment": "boda"}, headers=ho)
        assert r.status_code == 422 and not fake.calls
        assert c.post("/api/bodas", json={"name": "Peter", "phone": "0711 000001"}, headers=ho).json()["phone"] == "+254711000001"
        c.post("/api/bodas", json={"name": "John", "phone": "+254711000002"}, headers=ho)
        assert c.post("/api/bodas", json={"name": "Bad", "phone": "123"}, headers=ho).status_code == 422
        assert c.get("/api/bodas", headers=hh).status_code == 403
        assert c.put("/api/settings", json={"pickup_location": "Naivas Kabete", "delivery_address": "Lower Kabete, gate B",
                                            "house_phone": "0712345678"}, headers=ho).status_code == 200
        assert c.post(f"/api/drafts/{d['id']}/approve", json={"fulfilment": "boda"}, headers=hh).status_code == 403
        out = c.post(f"/api/drafts/{d['id']}/approve", json={"fulfilment": "boda"}, headers=ho).json()
        assert out["fulfil_status"] == "dispatching" and fake.calls[0][0] == "+254711000001"
        # webhook security
        v1 = _dispatch_id(fake.calls[0])
        assert _tw(c, f"/api/twilio/voice/{v1}", {}, good=False).status_code == 403
        voice = _tw(c, f"/api/twilio/voice/{v1}", {})
        assert voice.status_code == 200 and "<Gather" in voice.text and "Naivas Kabete" in voice.text
        # first boda declines -> second is called
        assert "Goodbye" in _tw(c, f"/api/twilio/gather/{v1}", {"Digits": "2"}).text
        assert len(fake.calls) == 2 and fake.calls[1][0] == "+254711000002"
        # second boda never answers -> nobody left
        v2 = _dispatch_id(fake.calls[1])
        assert _tw(c, f"/api/twilio/status/{v2}", {"CallStatus": "no-answer"}).status_code == 204
        row = next(x for x in c.get("/api/drafts", headers=ho).json() if x["id"] == d["id"])
        assert row["fulfil_status"] == "unassigned" and [x["status"] for x in row["dispatches"]] == ["declined", "no_answer"]
        # owner retries, first boda accepts, gets the list by SMS
        assert c.post(f"/api/drafts/{d['id']}/dispatch", headers=ho).json()["fulfil_status"] == "dispatching"
        v3 = _dispatch_id(fake.calls[2])
        assert fake.calls[2][0] == "+254711000001"
        assert "Thank you" in _tw(c, f"/api/twilio/gather/{v3}", {"Digits": "1"}).text
        to, body = fake.texts[-1]
        assert to == "+254711000001" and "Charcoal" in body and "Naivas Kabete" in body and "+254712345678" in body
        # late 'completed' callback must not undo the acceptance
        _tw(c, f"/api/twilio/status/{v3}", {"CallStatus": "completed"})
        row = next(x for x in c.get("/api/drafts", headers=hh).json() if x["id"] == d["id"])
        assert row["fulfil_status"] == "accepted" and row["boda"]["name"] == "Peter"
        assert c.post(f"/api/drafts/{d['id']}/dispatch", headers=ho).status_code == 409
        assert c.post(f"/api/drafts/{d['id']}/receive", json={}, headers=hh).status_code == 200


def test_push_notifications_and_daily_jobs():
    sent = []

    def fake_send(sub, payload):
        sent.append((sub.endpoint, payload["title"]))
        return "gone" if "dead" in sub.endpoint else "ok"

    notify.SEND = fake_send
    dialer.DIALER = FakeDialer()
    with TestClient(app) as c:
        ho, hh = _login(c, "Owner", "1111"), _login(c, "Helper", "2222")
        assert c.get("/api/push/key", headers=hh).json()["key"] == "BPUB"
        sub = lambda ep: {"endpoint": ep, "keys": {"p256dh": "k", "auth": "a"}}
        assert c.post("/api/push/subscribe", json=sub("https://push.test/helper"), headers=hh).status_code == 200
        assert c.post("/api/push/subscribe", json=sub("https://push.test/dead"), headers=hh).status_code == 200
        assert c.post("/api/push/subscribe", json=sub("http://insecure"), headers=hh).status_code == 422
        d = _new_order(c, ho, "Candles")
        c.post(f"/api/drafts/{d['id']}/approve", json={"fulfilment": "self"}, headers=ho)
        assert ("https://push.test/helper", "Order approved") in sent
        # dead endpoint was pruned after the 410-style response
        from app.db import SessionLocal
        from app.models import PushSub
        with SessionLocal() as s:
            assert s.query(PushSub).filter(PushSub.endpoint.like("%dead%")).count() == 0
            from orchestration import daily
            out = daily.morning(s)
            assert out["order_lines"] >= 0 and "expiring" in out
            assert "chores_left" in daily.evening(s)


def test_login_lockout():
    with TestClient(app) as c:
        for _ in range(5):
            assert c.post("/api/login", json={"name": "ghost", "pin": "0"}).status_code == 401
        assert c.post("/api/login", json={"name": "ghost", "pin": "0"}).status_code == 429


def test_short_delivery():
    with TestClient(app) as c:
        ho, hh = _login(c, "Owner", "1111"), _login(c, "Helper", "2222")
        d = _new_order(c, ho, "Cabbage")
        path = f"/api/drafts/{d['id']}"
        key = str(next(l["item_id"] for l in d["payload"]["lines"] if l["name"] == "Cabbage"))
        assert c.patch(path, headers=ho, json={"lines": []}).status_code == 422
        assert c.patch(path, headers=ho, json={"lines": [{"item_id": int(key), "qty": 3}]}).status_code == 200
        assert c.post(path+"/approve", headers=ho, json={"fulfilment": "self"}).status_code == 200
        for qty in [-1, 0, 4]:
            assert c.post(path+"/receive", headers=hh, json={"received": {key: qty}}).status_code == 422
        assert c.post(path+"/receive", headers=hh, json={"received": {key: 2}}).status_code == 200
        assert c.post(path+"/receive", headers=hh).status_code == 404
        assert next(i for i in c.get("/api/items", headers=hh).json() if i["name"] == "Cabbage")["qty"] == 2


def test_health_and_validation():
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"status": "ok"}
        ho = _login(c, "Owner", "1111")
        for item in [{"name": " "}, {"name": "Beans", "qty": -1}, {"name": "Salt", "qty": "NaN"}]:
            assert c.post("/api/items", headers=ho, json=item).status_code == 422


def test_production_settings(monkeypatch):
    import pytest
    from app.config import check_production
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError):
        check_production()
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setenv("SECRET_KEY", "a"*40)
    monkeypatch.setenv("SEED_DEMO", "0")
    with pytest.raises(RuntimeError):
        check_production()
    monkeypatch.setenv("OWNER_PIN", "100001")
    monkeypatch.setenv("HELPER_PIN", "200002")
    check_production()
