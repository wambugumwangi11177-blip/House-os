import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from fastapi.testclient import TestClient
from app.main import app
from app.households import open_home
from execution import settings
from orchestration import scheduler


def headers(data):
    return {"Authorization": "Bearer " + data["token"]}


def host(c):
    return headers(c.post("/api/login", json={"name":"Owner", "pin":"1111"}).json())


def invite(c):
    return c.post("/api/households/invite", headers=host(c)).json()["invite"]


def create(c, name):
    body = {"label":name, "pin":"188268", "code":invite(c)}
    result = c.post("/api/households/register", json=body)
    assert result.status_code == 200, result.text
    assert c.post("/api/households/register", json=body).status_code == 403
    return result.json()


def test_independent_homes_and_photos():
    with TestClient(app) as c:
        a, b = create(c, "Alpha"), create(c, "Beta")
        assert a["household"] != b["household"]
        for home, amount in [(a, 11), (b, 22)]:
            h = headers(home)
            assert c.post("/api/households/invite", headers=h).status_code == 403
            assert c.get("/api/items", headers=h).json() == []
            item = c.post("/api/items", headers=h, json={"name":"Tea", "qty":amount}).json()
            assert item["id"] == 1
            data = b"\xff\xd8"+home["label"].encode()
            photo = c.post("/api/photos", headers=h, json={"data_url":"data:image/jpeg;base64,"+base64.b64encode(data).decode()}).json()
            assert photo["id"] == 1
            c.post("/api/movements", headers=h, json={"item_id":1,"qty":1,"reason":"use","photo_id":1}).raise_for_status()
            c.put("/api/settings", headers=h, json={"weekly_budget":amount}).raise_for_status()
        for home, other, amount in [(a,b,11), (b,a,22)]:
            h = headers(home) | {"X-Household":other["household"]}
            assert c.get("/api/items?household="+other["household"], headers=h).json()[0]["qty"] == amount-1
            assert c.get("/api/dashboard", headers=h).json()["budget"]["weekly_budget"] == amount
            rows = c.get("/api/history", headers=h).json()
            assert len(rows) == 1
            assert c.get(rows[0]["photo_url"]).content == b"\xff\xd8"+home["label"].encode()
        assert all(row["name"]!="Tea" for row in c.get("/api/items", headers=host(c)).json())


def test_helper_and_recovery():
    with TestClient(app) as c:
        a,b = create(c,"One"),create(c,"Two")
        c.post("/api/access",headers=headers(a),json={"current":"188268","pin":"665544","role":"helper"}).raise_for_status()
        def login(code):
            return c.post("/api/login",json={"household":code,"name":"Helper","pin":"665544"})
        helper=login(a["household"]).json()
        assert login(b["household"]).status_code == 401
        assert c.get("/api/history",headers=headers(helper)).status_code == 403
        body={"pin":"452398","code":a["recovery"],"household":b["household"]}
        assert c.post("/api/households/recover",json=body).status_code==403
        body["household"]=a["household"]
        assert c.post("/api/households/recover",json=body).status_code==200
        assert c.post("/api/households/recover",json=body).status_code==403
        assert c.get("/api/items", headers=headers(a)).status_code==401
        assert c.get("/api/items", headers=headers(b)).status_code==200


def test_concurrent_invitation():
    with TestClient(app) as c:
        body={"label":"Race", "pin":"333333","code":invite(c)}
        with ThreadPoolExecutor(2) as pool:
            statuses=list(pool.map(lambda _: c.post("/api/households/register",json=body).status_code,range(2)))
        assert sorted(statuses)==[200,403]


def test_jobs_once_each(monkeypatch):
    with TestClient(app) as c:
        codes = [create(c, label)["household"] for label in ("R", "S")]
        monkeypatch.setattr(scheduler,"home_codes",lambda:codes)
        class Evening(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2032,1,2,19,tzinfo=tz)
        monkeypatch.setattr(scheduler,"datetime",Evening)
        scheduler.tick()
        for code in codes:
            with open_home(code) as s:
                assert settings.get(s,"job_morning") == settings.get(s,"job_evening") == "2032-01-02"
                assert settings.get(s,"job_backup") is None


def test_operations():
    from datetime import date
    with TestClient(app) as c:
        a = create(c,"Maple")
        h = headers(a)
        member = {"role":"driver","name":"Mo","pin":"826217"}
        uid = c.post("/api/work/member",headers=h,json=member).json()["id"]
        staff = headers(c.post("/api/login",json={**member,"household":a["household"]}).json())
        assert c.get("/api/items",headers=staff).status_code == 403
        assert "payroll" not in c.get("/api/work",headers=staff).json()["modules"]
        claim = {"kind":"claims","title":"Fuel","due":str(date.today()),"key":"claim-entry-1","data":{"amount":450,"category":"Transport","ref":"a1"}}
        entry = c.post("/api/work",headers=staff,json=claim).json()["id"]
        assert c.post("/api/work",headers=staff,json=claim).status_code==409
        url=f"/api/work/entry/{entry}/approve"
        assert c.post(url,headers=staff).status_code==409
        c.post(url,headers=h).raise_for_status()
        c.post("/api/items",headers=h,json={"name":"Milk","qty":0,"par_level":2,"reorder_qty":4}).raise_for_status()
        receipt={"vendor":"City","ref":"x1","key":"receipt-12345","total":99,"lines":[{"item_id":1,"qty":1,"price":100}]}
        assert c.post("/api/tools/receipt",headers=h,json=receipt).status_code==422
        receipt["total"]=100
        c.post("/api/tools/receipt",headers=h,json=receipt).raise_for_status()
        assert c.post("/api/tools/receipt",headers=h,json=receipt|{"key":"another-key"}).status_code==409
        assert c.get("/api/tools/report",headers=h).json()["total"]==550
        assert c.post("/api/tools/interpret",headers=h,json={"phrase":"maziwa mbili"}).json()["quantity"]==2
        c.put("/api/tools/policy",headers=h,json=dict(limit=5,budget_guard=False,require_prices=True,autonomy="Observe")).raise_for_status()
        c.post("/api/drafts/refresh",headers=h).raise_for_status()
        draft=c.get("/api/drafts",headers=h).json()[0]
        assert c.post(f"/api/drafts/{draft['id']}/approve",headers=h,json={"fulfilment":"self"}).status_code==422
        c.post("/api/tools/scenario",headers=h,json=dict(mode="Guests",start=str(date.today()),people=5,days=1,ceiling=5000,key="sample-scenario",commit=True)).raise_for_status()
        c.post(f"/api/work/member/{uid}/disable",headers=h).raise_for_status()
        assert c.get("/api/work",headers=staff).status_code==401


def test_private_demo():
    with TestClient(app) as c:
        a,b=[c.post("/api/demo").json() for _ in range(2)]
        owner,staff=headers(a["owner"]),headers(a["helper"])
        for path in ("work/admin","photos","access","push/subscribe","households/invite"):
            assert c.request("GET" if path=="work/admin" else "POST","/api/"+path,headers=owner,json={}).status_code==403
        for path in ("dashboard","work","items","tools/report","drafts"):
            c.get("/api/"+path,headers=owner).raise_for_status()
        draft=c.get("/api/drafts",headers=owner).json()[0]
        url=f"/api/drafts/{draft['id']}"
        c.post(url+"/approve",json={"fulfilment":"self"},headers=owner).raise_for_status()
        c.post(url+"/receive",json={},headers=staff).raise_for_status()
        assert not c.get("/api/drafts",headers=owner).json()
        assert c.get("/api/drafts",headers=headers(b["owner"])).json()[0]["status"]=="draft"
        body={"key":"sample-meal-1","recipe_id":2,"servings":1,"confirm":True}
        c.post("/api/tools/cook",headers=owner,json=body).raise_for_status()
        assert c.post("/api/tools/cook",headers=owner,json=body).status_code==409


def test_login_validation_does_not_echo_inputs():
    with TestClient(app) as c:
        body={"name":"Owner","household":"invalid-household-input","pin":"3"*65}
        r=c.post("/api/login",json=body)
        assert r.status_code==422 and "12-character" in r.text
        assert body["pin"] not in r.text and body["household"] not in r.text
