"""
test_shopping.py

Owner: Shaden (Products)
Purpose: Tests for GET /rooms/{id}/shopping and POST /rooms/{id}/shopping/swap, on a copy of
data/rooms/sample_room.json and the mock products (plus a few extra rows for swaps).
The routes are mounted on a test app, so this does not depend on main.py.
"""

import copy
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import store
from backend.app.errors import register_error_handlers
from backend.app.routes import shopping
from backend.app.routes.auth import current_user
from backend.schemas.api import User
from backend.schemas.room import Room
from backend.tools import budget as budget_mod
from backend.tools.catalog import COLUMNS, MOCK_CATALOG, get_catalog, use_catalog

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
ROOM_ID = "room_shoptest"
OWNER = "u_owner"


@pytest.fixture(autouse=True)
def mock_catalog():
    use_catalog(MOCK_CATALOG)
    yield
    use_catalog(None)


@pytest.fixture(autouse=True)
def no_solver(monkeypatch):
    def fail(*a, **k):
        raise AssertionError("Solver called unexpectedly")
    monkeypatch.setattr(budget_mod, "try_product", fail)


def as_user(user_id: str):
    return lambda: User(id=user_id, name="Test", email=f"{user_id}@example.com",
                        created_at=datetime.now(timezone.utc))


def make_app(user_id: str | None = OWNER) -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(shopping.router, prefix="/api")
    if user_id:
        app.dependency_overrides[current_user] = as_user(user_id)
    return app


@pytest.fixture
def client() -> TestClient:
    """Signed in as the room's owner."""
    return TestClient(make_app())


def put_room(**intake) -> Room:
    """A copy of the sample room under its own id, owned by OWNER."""
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    data["id"] = ROOM_ID
    data["intake"].update(intake)
    return store.create_room(Room.model_validate(data), OWNER)


@pytest.fixture(autouse=True)
def fresh_db():
    """Every test gets its own empty in-memory database; afterwards a fresh seeded one,
    so other test files still find the demo room."""
    store.init_db("sqlite://", seed=False)
    yield
    store.init_db("sqlite://")


def row(pid, category, w, d, price, tags, **kw) -> dict:
    r = {"product_id": pid, "name": f"Test {category}", "category": category, "store": "ABYAT",
         "width_cm": w, "depth_cm": d, "height_cm": kw.pop("h", 50), "price_sar": price,
         "url": f"https://www.abyat.com/{pid}", "image_file": f"{pid}.jpg", "style_tags": tags,
         "added_by": "Shaden", "verified": "TRUE", "notes": "", "room_type": "both",
         "seats": "", "image_url": ""}
    r.update(kw)
    return r


def mock_plus(tmp_path: Path, extra: list[dict], keep_mock: bool = True) -> None:
    with MOCK_CATALOG.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f)) if keep_mock else []
    path = tmp_path / "products.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows + extra)
    use_catalog(path)


def swap(client, body):
    return client.post(f"/api/rooms/{ROOM_ID}/shopping/swap", json=body)


# ---------------------------------------------------------------------------
# GET /shopping
# ---------------------------------------------------------------------------


def test_shopping_list_of_the_sample_room(client):
    put_room()
    r = client.get(f"/api/rooms/{ROOM_ID}/shopping")
    assert r.status_code == 200
    body = r.json()
    assert (body["total_sar"], body["limit_sar"], body["remaining_sar"], body["within_budget"]) == (
        7244, 15000, 7756, True)
    assert [(g["store"], g["subtotal_sar"]) for g in body["stores"]] == [
        ("Home Centre", 3748), ("IKEA", 2148), ("Homes R Us", 1199), ("ABYAT", 149)]
    assert sum(g["subtotal_sar"] for g in body["stores"]) == body["total_sar"]
    (night,) = [l for g in body["stores"] for l in g["lines"] if l["category"] == "nightstand"]
    assert (night["qty"], night["item_indexes"], night["line_total_sar"]) == (2, [1, 2], 698)


def test_lines_copy_the_catalog(client):
    put_room()
    body = client.get(f"/api/rooms/{ROOM_ID}/shopping").json()
    cat = get_catalog()
    for line in (l for g in body["stores"] for l in g["lines"]):
        p = cat.get(line["product_id"])
        assert (line["unit_price_sar"], line["w_cm"], line["d_cm"], line["h_cm"], line["url"]) == (
            p.price_sar, p.width_cm, p.depth_cm, p.height_cm, p.url)


def test_owned_items_are_listed_but_not_priced(client):
    put_room(keep_items=["p_0001"])
    body = client.get(f"/api/rooms/{ROOM_ID}/shopping").json()
    assert [l["product_id"] for l in body["owned"]] == ["p_0001"]
    assert body["owned"][0]["line_total_sar"] == 0 and body["total_sar"] == 7244 - 3299


def test_over_budget_shows_a_negative_remainder(client):
    put_room(budget_sar=5000)
    body = client.get(f"/api/rooms/{ROOM_ID}/shopping").json()
    assert (body["remaining_sar"], body["within_budget"]) == (-2244, False)


def test_routes_are_mounted_in_the_app():
    from backend.app.main import app

    store.init_db("sqlite://")  # seeds room_01, the ownerless demo room
    app.dependency_overrides[current_user] = as_user(OWNER)
    try:
        r = TestClient(app).get("/api/rooms/room_01/shopping")  # read only
    finally:
        app.dependency_overrides.pop(current_user, None)
    assert r.status_code == 200 and r.json()["total_sar"] == 7244
    paths = app.openapi()["paths"]
    assert "/api/rooms/{room_id}/shopping" in paths and "/api/rooms/{room_id}/shopping/swap" in paths


def test_suggestion_carries_the_alternatives_catalog_details(client, tmp_path):
    put_room(budget_sar=7500)  # close to the 7,244 SAR total: swaps are suggested
    mock_plus(tmp_path, [row("p_3001", "nightstand", 40, 35, 199, "japandi",
                             image_url="https://www.abyat.com/p_3001.jpg")])
    (s,) = client.get(f"/api/rooms/{ROOM_ID}/shopping").json()["suggestions"]
    assert (s["alternative_name"], s["alternative_url"], s["alternative_image_url"]) == (
        "Test nightstand", "https://www.abyat.com/p_3001", "https://www.abyat.com/p_3001.jpg")


def test_unknown_room(client):
    r = client.get("/api/rooms/nope/shopping")
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"


def test_someone_elses_room_looks_missing():
    put_room()
    other = TestClient(make_app("u_other"))
    r = other.get(f"/api/rooms/{ROOM_ID}/shopping")
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"
    r = swap(other, {"product_id": "p_1001", "alternative_id": "p_1002"})
    assert r.status_code == 404
    assert store.get_room(ROOM_ID) == put_room_unchanged()


def put_room_unchanged() -> Room:
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    data["id"] = ROOM_ID
    return Room.model_validate(data)


def test_signed_out_is_401():
    put_room()
    anon = TestClient(make_app(None))
    assert anon.get(f"/api/rooms/{ROOM_ID}/shopping").status_code == 401
    r = swap(anon, {"product_id": "p_1001", "alternative_id": "p_1002"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


def test_product_missing_from_the_catalog(client, tmp_path):
    put_room()
    mock_plus(tmp_path, [row("p_3001", "rug", 200, 300, 900, "minimal")], keep_mock=False)
    r = client.get(f"/api/rooms/{ROOM_ID}/shopping")
    assert r.status_code == 409 and "p_0001" in r.json()["error"]["message"]


# ---------------------------------------------------------------------------
# POST /shopping/swap
# ---------------------------------------------------------------------------


def test_swap_to_a_smaller_cheaper_product(client, tmp_path):
    before = put_room(budget_sar=7500)
    mock_plus(tmp_path, [row("p_3001", "nightstand", 40, 35, 199, "japandi")])
    body = client.get(f"/api/rooms/{ROOM_ID}/shopping").json()
    (s,) = body["suggestions"]
    r = swap(client, {"product_id": s["product_id"], "alternative_id": s["alternative_id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["fit"], out["saving_sar"], out["shopping"]["total_sar"]) == ("smaller", 300, 6944)

    saved = store.get_room(ROOM_ID)
    for i in (1, 2):
        new, old = saved.items[i], before.items[i]
        assert (new.product_id, new.w_cm, new.d_cm, new.price_sar) == ("p_3001", 40, 35, 199)
        assert (new.x_cm, new.y_cm, new.rotation_deg) == (old.x_cm, old.y_cm, old.rotation_deg)
        assert "japandi" in new.reason
    assert saved.budget.total_sar == 6944
    assert saved.items[0] == before.items[0]  # other items untouched


def test_swap_to_a_bigger_product_asks_the_solver(client, tmp_path, monkeypatch):
    put_room()
    mock_plus(tmp_path, [row("p_3001", "wardrobe", 130, 60, 999, "minimal", h=200)])

    def solver(room: dict, product: dict, replace_index=None):
        new = copy.deepcopy(room)
        old = new["items"][replace_index]
        new["items"][replace_index] = {**old, **product}  # keep the old position
        return {"fits": True, "failed": [], "room": new}

    monkeypatch.setattr(budget_mod, "try_product", solver)
    r = swap(client, {"product_id": "p_0002", "alternative_id": "p_3001"})
    assert r.status_code == 200, r.text
    assert (r.json()["fit"], r.json()["saving_sar"]) == ("solver", 451)
    assert store.get_room(ROOM_ID).items[3].w_cm == 130

    monkeypatch.setattr(budget_mod, "try_product",
                        lambda *a, **k: {"fits": False, "failed": ["walkway_min_60"], "room": {}})
    mock_plus(tmp_path, [row("p_3001", "wardrobe", 130, 60, 999, "minimal", h=200),
                         row("p_3002", "wardrobe", 140, 60, 800, "minimal", h=200)])
    r = swap(client, {"product_id": "p_3001", "alternative_id": "p_3002"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "no_fit" and "walkway_min_60" in r.json()["error"]["message"]


@pytest.mark.parametrize("extra, body, expected", [
    (row("p_3001", "nightstand", 40, 35, 99, "classic_gulf"),
     {"product_id": "p_0003", "alternative_id": "p_3001"}, "shares no style"),
    (row("p_3001", "nightstand", 40, 35, 499, "japandi"),
     {"product_id": "p_0003", "alternative_id": "p_3001"}, "not cheaper"),
    (row("p_3001", "table", 40, 35, 99, "japandi"),
     {"product_id": "p_0003", "alternative_id": "p_3001"}, "not a nightstand"),
    (row("p_3001", "nightstand", 40, 35, 99, "japandi", verified="FALSE"),
     {"product_id": "p_0003", "alternative_id": "p_3001"}, "not verified"),
    (row("p_3001", "nightstand", 40, 35, 99, "japandi"),
     {"product_id": "p_0004", "alternative_id": "p_3001"}, "not in this room"),
    (row("p_3001", "nightstand", 40, 35, 99, "japandi"),
     {"product_id": "p_0003", "alternative_id": "p_3999"}, "unknown product"),
])
def test_swap_that_breaks_a_rule_is_refused(client, tmp_path, extra, body, expected):
    before = put_room()
    mock_plus(tmp_path, [extra])
    r = swap(client, body)
    assert r.status_code == 422 and expected in r.json()["error"]["message"]
    assert store.get_room(ROOM_ID) == before  # nothing saved


def test_owned_item_is_never_swapped(client, tmp_path):
    put_room(keep_items=["p_0003"])
    mock_plus(tmp_path, [row("p_3001", "nightstand", 40, 35, 199, "japandi")])
    r = swap(client, {"product_id": "p_0003", "alternative_id": "p_3001"})
    assert r.status_code == 422 and "own item" in r.json()["error"]["message"]


def test_bigger_product_for_identical_items_is_refused(client, tmp_path):
    put_room()
    mock_plus(tmp_path, [row("p_3001", "nightstand", 50, 45, 199, "japandi")])
    r = swap(client, {"product_id": "p_0003", "alternative_id": "p_3001"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_fit"


@pytest.mark.parametrize("body", [
    {"product_id": "p_0003"},
    {"product_id": "nightstand", "alternative_id": "p_3001"},
    {"product_id": "p_0003", "alternative_id": "p_3001", "price_sar": 1},
])
def test_bad_swap_body(client, body):
    put_room()
    r = swap(client, body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
