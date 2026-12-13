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


def test_match_and_automation():
    from datetime import date,timedelta
    from execution.routines import materialize
    p="/api/work/plus/"
    today=date.today()
    with TestClient(app) as c:
        pair=c.post("/api/demo").json()
        h,staff=headers(pair["owner"]),headers(pair["helper"])
        bill=c.get("/api/bills",headers=h).json()["bills"][0]
        pay=dict(bill_id=bill["id"],paid=str(today),due=bill["next_due"],amount=bill["amount"],reference="DEMO123456")
        assert c.post(p+"reconcile",headers=staff,json=pay).status_code==403
        assert c.post(p+"reconcile",headers=h,json=pay|dict(amount=10)).status_code==422
        assert not c.post(p+"reconcile",headers=h,json=pay).json()["confirmed"]
        pay["confirm"]=True
        assert c.post(p+"reconcile",headers=h,json=pay).json()["confirmed"]
        assert c.post(p+"reconcile",headers=h,json=pay).status_code==409
        updated=next(x for x in c.get("/api/bills",headers=h).json()["bills"] if x["id"]==bill["id"])
        assert c.post(p+"reconcile",headers=h,json=pay|dict(due=updated["next_due"])).status_code==409
        c.post(p+"clock/in",headers=staff).raise_for_status()
        assert c.post(p+"clock/in",headers=staff).status_code==409
        assert c.get(p+"hours",headers=h).json()[0]["me"] is False
        c.post(p+"clock/out",headers=staff).raise_for_status()
        routine=dict(title="Check flowers",place="Outside",interval=1,staff=2,due=str(today),key="routine-key-1")
        assert c.post(p+"routines",headers=h,json=routine).json()["created"]==1
        task=next(x for x in c.get("/api/work",headers=staff).json()["entries"] if x["title"]==routine["title"])
        with open_home(pair["owner"]["household"]) as db:
            assert materialize(db,today+timedelta(days=1))==0
            db.commit()
        c.post(f"/api/work/entry/{task['id']}/complete",headers=staff).raise_for_status()
        with open_home(pair["owner"]["household"]) as db:
            assert materialize(db,today+timedelta(days=2))==1
        assert c.get(p+"risk",headers=h).json()[0]["risk"]==100
        path=c.post(p+"route",headers=h,json=[{"name":str(i),"lat":0,"lon":i} for i in [0,2,1]]).json()
        assert path["order"][0]==path["order"][-1]=="0" and 444<path["km"]<445


def test_provider_boundaries(monkeypatch):
    from orchestration import llm
    import httpx
    called=[]
    def fake(*args):
        called.append(True)
        return {"answer":"Mock response","proposals":[{"type":"delete_everything"}]}
    monkeypatch.setenv("OPENROUTER_API_KEY","dummy")
    monkeypatch.setattr(llm,"ask",fake)
    with TestClient(app) as c:
        h=headers(create(c,"West"))
        demo=headers(c.post("/api/demo").json()["owner"])
        assert c.post("/api/ask",headers=h,json={"question":"bili"}).json()["mode"]=="rules"
        assert c.post("/api/ask",headers=demo,json={"question":"test","cloud":True}).json()["mode"]=="rules"
        assert not called
        assert c.post("/api/ask",headers=h,json={"question":"test","cloud":True}).json()["mode"]=="rules"
        monkeypatch.setenv("ALLOW_INVITED_AI","1")
        out=c.post("/api/ask",headers=h,json={"question":"test","cloud":True}).json()
        assert called and out["rejected"] and not out["staged"]
        endpoint="/api/work/plus/checkout"
        checkout=dict(checkout="ws_CO_SAMPLE")
        for key in ("KEY","SECRET","SHORTCODE","PASSKEY"):monkeypatch.setenv("MPESA_"+key,"test")
        assert c.post(endpoint,headers=h,json=checkout).status_code==403
        assert c.post(endpoint,headers=demo,json=checkout).status_code==403
        def mock(request):
            assert request.url.host=="sandbox.safaricom.co.ke"
            if request.method=="GET":return httpx.Response(200,json={"access_token":"test"})
            return httpx.Response(200,json={"ResultCode":0,"CheckoutRequestID":checkout["checkout"]})
        monkeypatch.delenv("MPESA_ENV",raising=False)
        client=httpx.Client
        monkeypatch.setattr(httpx,"Client",lambda **kw:client(transport=httpx.MockTransport(mock),**kw))
        assert c.post(endpoint,headers=host(c),json=checkout).json()["status"]=="successful"


def test_shelf_barcode():
    import zxingcpp,io
    from PIL import Image
    code="1234567890128"
    barcode=zxingcpp.create_barcode(code,zxingcpp.BarcodeFormat.EAN13)
    pic=Image.frombytes("L",tuple(reversed(barcode.to_image(scale=3).shape)),bytes(barcode.to_image(scale=3)))
    buf=io.BytesIO()
    pic.save(buf,format="PNG")
    data={"image":base64.b64encode(buf.getvalue()).decode()}
    with TestClient(app) as c:
        h=headers(create(c,"Shelf"))
        it=c.post("/api/items",headers=h,json={"name":"Coffee","qty":3}).json()
        c.put("/api/tools/reference/"+str(it["id"]),headers=h,json={"barcode":code}).raise_for_status()
        url="/api/work/plus/shelf"
        assert c.post(url,headers=headers(c.post("/api/demo").json()["owner"]),json=data).status_code==403
        result=c.post(url,headers=h,json=data).json()
        assert result["method"]=="barcodes" and result["matches"][0]["name"]=="Coffee"
        assert c.get("/api/items",headers=h).json()[0]["qty"]==3


def test_readings_and_payments():
    from datetime import timedelta
    from app.utilities import local_now

    with TestClient(app) as c:
        h = headers(create(c, "Meters"))
        end = local_now().replace(second=0, microsecond=0)

        def record(service, kind, days, units=None, **extra):
            at = (end - timedelta(days=days)).isoformat()
            return c.post(
                "/api/utilities",
                headers=h,
                json=dict(
                    service=service,
                    kind=kind,
                    units=units,
                    at=at,
                    key=service + kind + at,
                    **extra,
                ),
            )

        record("water", "reading", 2, 100).raise_for_status()
        record("water", "reading", 0, 101.2).raise_for_status()
        record("electricity", "balance", 2, 12).raise_for_status()
        record(
            "electricity", "load", 1, 35, amount=1000, reference="DEMOTEST99"
        ).raise_for_status()
        record("electricity", "balance", 0, 33).raise_for_status()
        assert (
            record(
                "water", "payment", 0, amount=1000, reference="demotest99"
            ).status_code
            == 409
        )
        d = c.get("/api/utilities", headers=h).json()
        assert d["water"]["daily"] == 0.6
        assert d["electricity"]["daily"] == 7
        assert d["electricity"]["cover"] == 4.7
        assert c.get("/api/tools/report", headers=h).json()["total"] == 1000
        assert (
            record("electricity", "payment", 0, amount=25, token="raw").status_code
            == 422
        )


def test_utility_bill_link_and_family_methods():
    from app.utilities import local_now

    with TestClient(app) as c:
        demo = c.post("/api/demo").json()
        assert len(demo) == 11
        owner, chef = headers(demo["owner"]), headers(demo["chef"])
        assert c.get("/api/utilities", headers=chef).status_code == 403
        assert (
            c.get("/api/utilities", headers=headers(demo["helper"])).status_code == 403
        )
        d = c.get("/api/utilities", headers=owner).json()
        assert len(d["water"]["intervals"]) == 89
        bill = next(
            x
            for x in c.get("/api/bills", headers=owner).json()["bills"]
            if x["name"] == "Water"
        )

        def cost():
            return c.get("/api/tools/report", headers=owner).json()["total"]

        old = cost()
        payment = dict(
            key="test-water-bill",
            service="water",
            kind="payment",
            at=local_now().isoformat(),
            bill_id=bill["id"],
            amount=bill["amount"],
            due=bill["next_due"],
        )
        c.post("/api/utilities", headers=owner, json=payment).raise_for_status()
        assert c.post("/api/utilities", headers=owner, json=payment).status_code == 409
        assert round(cost() - old, 2) == 2350
        original = next(
            x for x in c.get("/api/recipes", headers=chef).json() if x["id"] == 4
        )
        data = dict(
            name="Soft ugali",
            parent=4,
            key="soft-ugali-01",
            servings=5,
            steps="Fold slowly",
            ingredients=original["ingredients"],
        )
        created = c.post("/api/recipes/notebook", headers=chef, json=data)
        created.raise_for_status()
        rs = c.get("/api/recipes", headers=owner).json()
        assert original in rs
        assert next(x for x in rs if x["id"] == created.json()["id"])["parent"] == 4
        plan = c.post(
            "/api/tools/cook",
            headers=chef,
            json=dict(
                recipe_id=created.json()["id"], servings=10, key="soft-ugali-use"
            ),
        ).json()
        assert plan["needs"][0]["need"] == 1.1
        soap = next(
            x
            for x in c.get("/api/items", headers=chef).json()
            if x["category"] != "food"
        )
        data.update(name="Invalid", ingredients=[dict(item=soap["name"], qty=1)])
        assert (
            c.post("/api/recipes/notebook", headers=chef, json=data).status_code == 422
        )


def test_recipe_drafts_require_review(monkeypatch):
    from orchestration import llm

    with TestClient(app) as c:
        h = headers(create(c, "Kitchen"))
        c.post(
            "/api/items",
            headers=h,
            json=dict(name="Maize flour", category="food", qty=5, unit="kg"),
        ).raise_for_status()
        monkeypatch.setattr(llm, "enabled_for", lambda db: True)
        body = dict(style="Creative", request="Ugali")
        draft = dict(
            name="Squares",
            servings=4,
            ingredients=[dict(item="Maize flour", qty=0.4)],
            steps="Fold, slice and crisp.",
        )
        monkeypatch.setattr(llm, "ask", lambda *args: dict(proposals=[draft]))
        assert (
            c.post("/api/recipes/idea", headers=h, json=body).json()["origin"]
            == "AI draft"
        )
        assert not c.get("/api/recipes", headers=h).json()
        draft["ingredients"][0]["item"] = "unknown"
        assert c.post("/api/recipes/idea", headers=h, json=body).status_code == 422
        assert c.get("/api/items", headers=h).json()[0]["qty"] == 5
        q = c.post(
            "/api/ask", headers=h, json={"question": "Water and electricity usage?"}
        ).json()
        assert "Water" in q["answer"] and "Electricity" in q["answer"]


def test_ai_failover_and_validation(monkeypatch):
    from orchestration import llm
    import httpx

    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy")
    seen = []

    def reply(url, json, **kwargs):
        assert url == "https://openrouter.ai/api/v1/chat/completions"
        assert (
            json["provider"].get("data_collection") == "deny"
            if json["model"] == llm.MODELS[0]
            else json["provider"].get("zdr") is True
        )
        seen.append(json["model"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [
                    {
                        "message": {
                            "content": "invalid"
                            if len(seen) == 1
                            else '{"answer":"Review water","proposals":[]}'
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx, "post", reply)
    assert llm.ask("test", "q", {})["model"] == llm.MODELS[1]
    assert seen == list(llm.MODELS)
    with TestClient(app) as c:
        h = host(c)
        monkeypatch.setattr(
            llm, "complete", lambda *args: (_ for _ in ()).throw(ValueError())
        )
        r = c.post(
            "/api/ask", headers=h, json={"question": "How is the house?", "cloud": True}
        ).json()
        assert r["mode"] == "rules" and not r["staged"]


def test_patterns_and_preferences():
    with TestClient(app) as c:
        demo = c.post("/api/demo").json()
        h = headers(demo["owner"])
        base = "/api/work/plus/"
        d = c.get(base + "briefing", headers=h).json()
        assert d["frequent"]["Our Sunday ugali"] == 6
        assert d["preferences"] == ["Prefer firm ugali"]
        assert any(x["peak"] for x in d["patterns"])
        assert any("visitors" in x[0] for x in d["notes"])
        assert (
            c.get(base + "briefing", headers=headers(demo["chef"])).status_code == 403
        )
        c.post(base + "taste/4/avoid", headers=h).raise_for_status()
        assert all(
            x["recipe_id"] != 4
            for x in c.post("/api/meals/suggest", headers=h, json={}).json()
        )
        other = headers(c.post("/api/demo").json()["owner"])
        assert (
            next(
                x for x in c.get("/api/recipes", headers=other).json() if x["id"] == 4
            )["taste"]
            == "neutral"
        )


def test_unusual_week():
    from execution.steward import usage_patterns, local
    from app.models import Movement, Item
    from app.db import now
    from datetime import timedelta

    with TestClient(app) as c:
        home = create(c, "Patterns")
        with open_home(home["household"]) as db:
            db.add(Item(name="Soap", unit="L", category="soap", qty=2))
            db.flush()
            for age in range(1, 36):
                db.add(
                    Movement(
                        user_id=1,
                        item_id=1,
                        ts=now() - timedelta(days=age),
                        delta=-2 if age <= 7 else -1,
                        reason="use",
                    )
                )
            db.flush()
            row = usage_patterns(db, local(now()))[0]
            assert row["unusual"] and row["typical"] == 7 and row["last"] == 14


def test_alternate_only_for_missing_qwen_route(monkeypatch):
    from orchestration import llm
    import httpx

    seen = []

    def send(model, *args):
        seen.append(model)
        if model == llm.MODELS[1]:
            httpx.Response(
                404, request=httpx.Request("POST", "https://openrouter.ai")
            ).raise_for_status()
        return {"answer": "ok", "model": model}

    monkeypatch.setattr(llm, "complete", send)
    assert llm.routed(llm.MODELS[1], "test", "hello", {})["model"] == llm.ALTERNATE
    assert seen == [llm.MODELS[1], llm.ALTERNATE]


def test_sample_generation(monkeypatch):
    from app import cookbook
    from orchestration import llm

    monkeypatch.setattr(cookbook, "SAMPLES", {})
    monkeypatch.setattr(
        llm, "ask", lambda *args: dict(answer="3 kg", model="test", proposals=[])
    )
    monkeypatch.setattr(
        llm,
        "complete",
        lambda model, *args: dict(
            model=model,
            proposals=[
                dict(
                    name="Ugali",
                    servings=4,
                    ingredients=[dict(item="maize flour", qty=0.4)],
                    steps="Stir thoroughly.",
                )
            ],
        ),
    )
    cookbook.sample_ideas()
    assert set(cookbook.SAMPLES) == {"Practical", "Creative"}


def test_qwen_routing_consent(monkeypatch):
    import httpx
    from orchestration import llm

    seen = []
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")

    def reply(url, json, **kwargs):
        seen.append(json["provider"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "{}"}}]},
        )

    monkeypatch.setattr(httpx, "post", reply)
    llm.complete(llm.MODELS[1], "", "", {})
    llm.complete(llm.ALTERNATE, "", "", {})
    llm.complete(llm.RESERVE_MODEL, "", "", {})
    assert seen[0]["zdr"] and seen[1]["zdr"] and seen[2]["data_collection"] == "deny"


def test_live_route_order_when_qwen_missing(monkeypatch):
    from orchestration import llm
    import httpx

    seen = []

    def send(model, *args):
        seen.append(model)
        if model.startswith("qwen/"):
            httpx.Response(
                404, request=httpx.Request("POST", "https://openrouter.ai")
            ).raise_for_status()
        if model == llm.MODELS[0]:
            raise ValueError("invalid")
        return {"model": model, "answer": "Ready", "proposals": []}

    monkeypatch.setattr(llm, "complete", send)
    assert llm.ask("test", "q", {})["model"] == llm.RESERVE_MODEL
    assert seen == [*llm.MODELS, llm.ALTERNATE, llm.RESERVE_MODEL]


def test_forecast_replay_by_home():
    with TestClient(app) as c:
        demo = c.post("/api/demo").json()
        base = "/api/work/plus/accuracy/"
        owner = headers(demo["owner"])
        assert c.get(base + "7", headers=headers(demo["helper"])).status_code == 403
        assert c.get(base + "2", headers=owner).status_code == 422
        for days, expected in [(7, 8), (30, 2), (90, 0)]:
            data = c.get(base + str(days), headers=owner).json()
            assert data["demo"]
            for x in data["items"]:
                if x["name"] in ("Milk", "Electricity", "Water"):
                    assert x["live"] is None
                    s = x["estimate"]["replay"]
                    assert (s["n"] if s else 0) == expected
        real = headers(create(c, "No sample history"))
        rows = c.get(base + "7", headers=real).json()["items"]
        assert len(rows) == 2 and not any(x["estimate"] for x in rows)


def test_walk_forward_no_leakage_and_zero_demand():
    from execution.accuracy import evaluate, DAY

    times = [datetime(2025, 1, 1) + i * DAY for i in range(85)]
    values = [1] * 77
    a = evaluate(times, values + [1] * 7, 7)
    b = evaluate(times, values + [40] * 7, 7)
    assert a["replay"]["error"] == 0
    assert b["replay"]["recent"][0]["predicted"] == 7
    assert b["replay"]["recent"][0]["actual"] == 280
    assert b["replay"]["bias"] < 0
    assert evaluate(times, [0] * 84, 7, True)["replay"]["error"] is None
    assert evaluate([times[0], times[-1]], [100], 7, True)["replay"] is None


def test_issued_forecast_stays_frozen(monkeypatch):
    from execution import accuracy
    from app.models import Item, Movement, ForecastIssue
    from sqlalchemy import select
    from datetime import timedelta

    at = datetime(2026, 6, 1, 9)
    with TestClient(app) as c:
        home = create(c, "Real forecasts")
        with open_home(home["household"]) as db:
            db.add(Item(name="Milk", unit="L", category="food", qty=1))
            db.flush()

            def use(day, amount):
                db.add(
                    Movement(
                        item_id=1,
                        ts=at + timedelta(days=day),
                        user_id=1,
                        reason="use",
                        delta=-amount,
                    )
                )

            for d in range(-56, 0):
                use(d, 1)
            monkeypatch.setattr(accuracy, "now", lambda: at)
            accuracy.snapshot(db)
            db.commit()
            accuracy.snapshot(db)
            for d in range(1, 8):
                use(d, 2)
            db.commit()
            monkeypatch.setattr(accuracy, "now", lambda: at + timedelta(days=8))
            assert len(list(db.scalars(select(ForecastIssue)))) == 1
            row = accuracy.report(db, 7)["items"][0]
            assert row["live"]["error"] == 50
            assert row["live"]["recent"][0]["predicted"] == 7
            assert row["live"]["recent"][0]["actual"] == 14
