"""Isolated sample home checks. No SMS, payments or live household writes."""
from fastapi.testclient import TestClient
from app.main import app


def sample():
    client = TestClient(app)
    users = client.post("/api/demo").json()
    client.headers["Authorization"] = "Bearer " + users["owner"]["token"]
    return client, users


def test_measured_cook():
    c, _ = sample()
    stock = lambda: c.get("/api/items").json()
    item = next(x for x in stock() if x["category"] == "food" and x["qty"] >= 1 and not x["expiry_date"])
    name = item["name"].lower()
    recipe = c.post("/api/recipes/notebook", json=dict(name="Test batch", servings=4, measured=True,
        steps="Test quantities", ingredients=[dict(item=name, qty=.5)], key="example-recipe-01"))
    assert recipe.status_code == 200, recipe.text
    body = dict(recipe_id=recipe.json()["id"], servings=6, key="example-cooking-01")
    cook = lambda **kw: c.post("/api/tools/cook", json={**body, **kw})
    assert cook().json()["needs"][0]["need"] == .75
    assert cook(amounts={"unexpected": 1}).status_code == 422
    assert cook(amounts={name: .7}).json()["needs"][0]["need"] == .7
    assert cook(amounts={name: .7}, confirm=True).status_code == 200
    assert cook(amounts={name: .7}, confirm=True).status_code == 409
    remaining = next(x for x in stock() if x["id"] == item["id"])
    assert abs(remaining["qty"] - item["qty"] + .7) < .0001


def test_pack():
    c, _ = sample()
    item = next(x for x in c.get("/api/items").json() if x["qty"] >= 1)
    path = "/api/tools/packs/" + str(item["id"])
    for action in ["opened", "checked", "finished"]:
        r = c.post(path, json=dict(action=action, size=1, key="check-pack-"+action))
        assert r.status_code == 200, r.text
    assert c.get(path).json()["opened"] is None
    assert next(x for x in c.get("/api/items").json() if x["id"] == item["id"])["qty"] == item["qty"]


def test_list():
    c, users = sample()
    draft = lambda: next((d for d in c.get("/api/drafts").json() if d["kind"]=="order" and d["status"]=="draft"), {})
    d = draft()
    body = dict(draft_id=d.get("id"), original=d.get("payload"), shop="Naivas", remember=True,
        lines=[dict(name="Sample detergent", qty=2, unit="bottle", brand="Sample")])
    assert c.post("/api/shopping", json=body).status_code == 200
    assert c.post("/api/shopping", json=body).status_code == 409
    assert c.post("/api/drafts/refresh").status_code == 200
    assert "Sample detergent" in draft()["text"]
    assert c.get("/api/shopping").json()["saved"]["pick:shop"] == "Naivas"
    c.headers["Authorization"] = "Bearer " + users["helper"]["token"]
    assert c.get("/api/shopping").status_code == 403
    assert c.post("/api/shopping",json=body).status_code == 403
