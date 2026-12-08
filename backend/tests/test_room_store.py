"""
test_room_store.py

Owner: Ahmed
Purpose: Tests for saving and loading rooms in the database (backend/app/store.py) and the
rooms routes with accounts: create, list my rooms (with cover render), get, delete, and owner checks.
Runs on a fresh in-memory SQLite database per test; no Docker needed.
"""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import store
from backend.app.errors import ApiError, register_error_handlers
from backend.app.routes import auth, rooms
from backend.schemas.room import Photo, Render, Room, StyleDNA

ROOM_BODY = {"type": "bedroom", "width_cm": 420, "length_cm": 380, "height_cm": 300,
             "lat": 24.71, "lng": 46.67}


@pytest.fixture
def client() -> TestClient:
    store.init_db("sqlite://")
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(auth.router, prefix="/api")
    app.include_router(rooms.router, prefix="/api")
    return TestClient(app)


def token_for(client: TestClient, email: str) -> dict[str, str]:
    r = client.post("/api/auth/signup", json={"name": "U", "email": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def sample_room() -> Room:
    return Room.model_validate(json.loads(store.SAMPLE_ROOM.read_text(encoding="utf-8")))


# --- store: save / load ---------------------------------------------------


def test_sample_room_is_seeded():
    store.init_db("sqlite://")
    assert store.get_room("room_01") == sample_room()


def test_first_use_connects_on_its_own(monkeypatch):
    # Routes never call init_db: the first store call must connect and seed by itself.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(store, "_engine", None)
    assert store.get_room("room_01").id == "room_01"


def test_save_and_load_round_trip():
    store.init_db("sqlite://", seed=False)
    room = sample_room().model_copy(update={"id": "room_test"})
    store.save_room(room)
    loaded = store.get_room("room_test")
    assert loaded == room
    # "pass" alias survives the JSON round trip
    assert loaded.checks is not None and loaded.checks.rules[0].passed is True


def test_save_room_updates_and_keeps_owner():
    store.init_db("sqlite://", seed=False)
    user = store.create_user("U", "u@example.com", "password123")
    room = store.create_room(sample_room().model_copy(update={"id": "room_x"}), user["id"])
    dna = StyleDNA(styles={"minimal": 1.0}, palette=["#FFFFFF"])
    store.save_room(room.model_copy(update={"style_dna": dna}))  # what taste.py does
    assert store.get_room("room_x").style_dna == dna
    assert [r["id"] for r in store.list_rooms(user["id"])] == ["room_x"]  # still the user's


def test_save_room_validates_before_writing():
    store.init_db("sqlite://", seed=False)
    room = sample_room()
    bad = room.model_copy(update={"photos": room.photos * 2})  # duplicate photo ids
    with pytest.raises(ValueError):
        store.save_room(bad)
    with pytest.raises(ApiError):
        store.get_room(room.id)  # nothing was written


def test_get_unknown_room():
    store.init_db("sqlite://", seed=False)
    with pytest.raises(ApiError) as exc:
        store.get_room("room_nope")
    assert exc.value.status_code == 404 and exc.value.code == "room_not_found"


def test_room_state_has_no_user_id():
    store.init_db("sqlite://", seed=False)
    user = store.create_user("U", "u@example.com", "password123")
    store.create_room(sample_room(), user["id"])
    with store._db().connect() as conn:
        state = conn.execute(store.rooms.select()).first().state
    assert "user_id" not in state


# --- routes ---------------------------------------------------------------


def test_create_list_and_get_my_room(client):
    h = token_for(client, "a@example.com")
    created = client.post("/api/rooms", json=ROOM_BODY, headers=h)
    assert created.status_code == 201
    room_id = created.json()["id"]

    listed = client.get("/api/rooms", headers=h)
    assert listed.status_code == 200
    assert [(r["id"], r["type"], r["width_cm"]) for r in listed.json()] == [(room_id, "bedroom", 420)]

    got = client.get(f"/api/rooms/{room_id}", headers=h)
    assert got.status_code == 200
    assert got.json() == created.json()


def test_list_shows_step_and_total(client):
    h = token_for(client, "a@example.com")
    new_id = client.post("/api/rooms", json=ROOM_BODY, headers=h).json()["id"]
    [row] = client.get("/api/rooms", headers=h).json()
    assert (row["id"], row["step"], row["total_sar"]) == (new_id, 1, None)

    # A finished room: the sample room (intake, taste, placed items, checks, budget) saved as theirs.
    user = store.user_for_token(h["Authorization"].split()[1])
    done = store.create_room(sample_room().model_copy(update={"id": "room_done"}), user["id"])
    rows = {r["id"]: r for r in client.get("/api/rooms", headers=h).json()}
    assert rows["room_done"]["step"] == 7
    assert rows["room_done"]["total_sar"] == done.budget.total_sar
    assert "state" not in rows["room_done"]  # the raw state never leaks into the list


@pytest.mark.parametrize("state,step", [
    ({}, 0),
    ({"room": {"type": "bedroom"}}, 1),
    ({"room": {}, "openings": [{"confirmed": False}]}, 1),
    ({"room": {}, "openings": [{"confirmed": True}]}, 2),
    ({"room": {}, "intake": {}}, 3),
    ({"room": {}, "intake": {}, "style_dna": {"styles": {"minimal": 1}}}, 4),
    ({"room": {}, "items": [{"x_cm": 10}], "checks": {"all_rules_pass": False}}, 5),
    ({"room": {}, "items": [{"x_cm": None}], "checks": {"all_rules_pass": False}}, 1),
    ({"room": {}, "items": [{"x_cm": 10}], "checks": {"all_rules_pass": True}}, 6),
    ({"room": {}, "budget": {"total_sar": 100}}, 7),
])
def test_room_step(state, step):
    assert rooms.room_step(state) == step


def test_list_is_newest_first(client):
    h = token_for(client, "a@example.com")
    first = client.post("/api/rooms", json=ROOM_BODY, headers=h).json()["id"]
    second = client.post("/api/rooms", json={**ROOM_BODY, "type": "majlis"}, headers=h).json()["id"]
    assert [r["id"] for r in client.get("/api/rooms", headers=h).json()] == [second, first]


def test_users_only_see_their_own_rooms(client):
    a, b = token_for(client, "a@example.com"), token_for(client, "b@example.com")
    room_id = client.post("/api/rooms", json=ROOM_BODY, headers=a).json()["id"]

    assert client.get("/api/rooms", headers=b).json() == []
    r = client.get(f"/api/rooms/{room_id}", headers=b)
    assert r.status_code == 404  # same answer as a missing room
    assert r.json()["error"]["code"] == "room_not_found"


def test_demo_room_is_readable_by_any_user(client):
    h = token_for(client, "a@example.com")
    assert client.get("/api/rooms/room_01", headers=h).status_code == 200
    assert client.get("/api/rooms", headers=h).json() == []  # but it is not listed as theirs


@pytest.mark.parametrize("method,path", [("post", "/api/rooms"), ("get", "/api/rooms"),
                                         ("get", "/api/rooms/room_01")])
def test_rooms_need_sign_in(client, method, path):
    r = client.request(method.upper(), path, json=ROOM_BODY if method == "post" else None)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_invalid_dimensions_still_reported(client):
    h = token_for(client, "a@example.com")
    r = client.post("/api/rooms", json={**ROOM_BODY, "width_cm": 50}, headers=h)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_dimensions"


# ------------------------------------------------------------------ cover render


def user_id(h: dict[str, str]) -> str:
    return store.user_for_token(h["Authorization"].split()[1])["id"]


def room_with_renders(room_id: str, render_ids: list[str]) -> Room:
    """The sample room as `room_id`, with its photo and renders under that id."""
    photo = Photo(id="ph_1", url=f"/uploads/{room_id}/ph_1.jpg", wall="north")
    renders = [Render(id=rid, url=f"/renders/{room_id}/{rid}.png", source_photo="ph_1") for rid in render_ids]
    return sample_room().model_copy(update={"id": room_id, "photos": [photo], "renders": renders})


def test_list_gives_the_latest_render_as_cover(client):
    h = token_for(client, "a@example.com")
    plain = client.post("/api/rooms", json=ROOM_BODY, headers=h).json()["id"]
    store.create_room(room_with_renders("room_rendered", ["r_1", "r_2", "r_3"]), user_id(h))
    rows = {r["id"]: r for r in client.get("/api/rooms", headers=h).json()}
    assert rows["room_rendered"]["cover_render_id"] == "r_3"  # the last one
    assert rows[plain]["cover_render_id"] is None


# ------------------------------------------------------------------ delete


def test_owner_deletes_room(client):
    h = token_for(client, "a@example.com")
    room_id = client.post("/api/rooms", json=ROOM_BODY, headers=h).json()["id"]
    r = client.delete(f"/api/rooms/{room_id}", headers=h)
    assert r.status_code == 204 and r.content == b""
    gone = client.get(f"/api/rooms/{room_id}", headers=h)
    assert gone.status_code == 404 and gone.json()["error"]["code"] == "room_not_found"
    assert client.get("/api/rooms", headers=h).json() == []


def test_cannot_delete_another_users_room(client):
    a, b = token_for(client, "a@example.com"), token_for(client, "b@example.com")
    room_id = client.post("/api/rooms", json=ROOM_BODY, headers=a).json()["id"]
    r = client.delete(f"/api/rooms/{room_id}", headers=b)
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"
    assert client.get(f"/api/rooms/{room_id}", headers=a).status_code == 200
    assert [x["id"] for x in client.get("/api/rooms", headers=a).json()] == [room_id]


def test_delete_unknown_room_is_404(client):
    h = token_for(client, "a@example.com")
    r = client.delete("/api/rooms/room_nope", headers=h)
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"


def test_demo_room_cannot_be_deleted(client):
    h = token_for(client, "a@example.com")
    assert client.delete("/api/rooms/room_01", headers=h).status_code == 404
    assert client.get("/api/rooms/room_01", headers=h).status_code == 200


def test_delete_needs_sign_in(client):
    h = token_for(client, "a@example.com")
    room_id = client.post("/api/rooms", json=ROOM_BODY, headers=h).json()["id"]
    r = client.delete(f"/api/rooms/{room_id}")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert client.get(f"/api/rooms/{room_id}", headers=h).status_code == 200


def test_delete_removes_the_rooms_files_only(client, tmp_path, monkeypatch):
    uploads, renders = tmp_path / "uploads", tmp_path / "renders"
    monkeypatch.setenv("GHURFA_UPLOADS_DIR", str(uploads))
    monkeypatch.setenv("GHURFA_RENDERS_DIR", str(renders))
    h = token_for(client, "a@example.com")
    store.create_room(room_with_renders("room_gone", ["r_1"]), user_id(h))
    store.create_room(room_with_renders("room_kept", ["r_1"]), user_id(h))
    for rid in ("room_gone", "room_kept"):
        (uploads / rid).mkdir(parents=True)
        (uploads / rid / "ph_1.jpg").write_bytes(b"jpg")
        (renders / rid).mkdir(parents=True)
        (renders / rid / "r_1.png").write_bytes(b"png")
        (renders / rid / "r_1.json").write_text("{}")

    assert client.delete("/api/rooms/room_gone", headers=h).status_code == 204
    assert not (uploads / "room_gone").exists()
    assert not (renders / "room_gone").exists()
    # The other room's files and the root folders stay.
    assert (uploads / "room_kept" / "ph_1.jpg").exists()
    assert (renders / "room_kept" / "r_1.png").exists()
    assert uploads.is_dir() and renders.is_dir()


def test_delete_with_missing_files_is_fine(client, tmp_path, monkeypatch):
    monkeypatch.setenv("GHURFA_UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("GHURFA_RENDERS_DIR", str(tmp_path / "renders"))
    h = token_for(client, "a@example.com")
    store.create_room(room_with_renders("room_nofiles", ["r_1"]), user_id(h))
    assert client.delete("/api/rooms/room_nofiles", headers=h).status_code == 204
    assert client.get("/api/rooms", headers=h).json() == []


# ------------------------------------------------------------------ production guard


def test_production_without_database_url_refuses_to_start(monkeypatch):
    monkeypatch.setenv("GHURFA_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        store.check_config()


def test_production_with_database_url_starts(monkeypatch):
    monkeypatch.setenv("GHURFA_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/db")
    store.check_config()  # no error


def test_local_without_database_url_still_falls_back(monkeypatch):
    monkeypatch.delenv("GHURFA_ENV", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    store.check_config()  # no error: local runs and tests keep using in-memory SQLite
