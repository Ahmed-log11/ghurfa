"""
test_photos.py

Owner: Person 2 (Vision)
Purpose: Tests for POST /rooms/{id}/photos and PATCH /rooms/{id}/openings, on the seeded
room_01 (data/rooms/sample_room.json) with a fake detector (no YOLO weights needed).
"""

from __future__ import annotations

import io
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app import store
from backend.app.main import app
from backend.app.routes import photos as photo_routes
from backend.app.routes.auth import current_user
from backend.schemas.api import User
from backend.tools.detection import Detection, PhotoDetections

ROOM_ID = "room_01"


def jpeg(size=(1000, 750)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (180, 170, 160)).save(buf, format="JPEG")
    return buf.getvalue()


def fake_detector(kind="window", x1=200, x2=500, conf=0.9, wall=None):
    """One box per photo of `wall` (every photo if None), in a 1000 px wide image."""
    def detect(photo):
        dets = [] if wall and photo.wall != wall else [
            Detection(kind=kind, x1=x1, y1=100, x2=x2, y2=400, confidence=conf)]
        return PhotoDetections(photo_id=photo.id, wall=photo.wall, image_width_px=1000, detections=dets)
    return detect


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    """Each test starts from the seeded room, saves photos in a temp folder."""
    monkeypatch.setenv("GHURFA_UPLOADS_DIR", str(tmp_path))
    before = store.get_room(ROOM_ID)
    yield
    store.save_room(before)
    app.dependency_overrides.clear()


@pytest.fixture
def client():
    app.dependency_overrides[current_user] = lambda: User(
        id="u_test", name="Test", email="test@example.com", created_at=datetime.now(timezone.utc))
    return TestClient(app)


def upload(client, walls, detector, files=None):
    app.dependency_overrides[photo_routes.detector_dep] = lambda: detector
    files = files or [("images", (f"{w}.jpg", jpeg(), "image/jpeg")) for w in walls]
    return client.post(f"/api/rooms/{ROOM_ID}/photos", files=files, data={"walls": walls})


# ---------------------------------------------------------------------------
# POST /photos
# ---------------------------------------------------------------------------


def test_upload_saves_photos_and_finds_openings(client, tmp_path):
    r = upload(client, ["west"], fake_detector("window", 200, 500, 0.9, wall="west"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["needs_more_photos"] is False and body["message"] is None

    room = store.get_room(ROOM_ID)
    new = room.photos[-1]
    assert new.wall == "west" and new.url == f"/uploads/{ROOM_ID}/{new.id}.jpg"
    assert (tmp_path / ROOM_ID / f"{new.id}.jpg").is_file()
    # west wall is 380 cm; pixels 200..500 of 1000 -> 114 cm wide; facing west the image
    # left is the south end, so the offset from the north end is 380 - 190 = 190 cm
    assert any(o["kind"] == "window" and o["wall"] == "west" and o["offset_cm"] == 190.0
               and o["width_cm"] == 114.0 for o in body["openings"])


def test_low_confidence_asks_for_another_photo(client):
    r = upload(client, ["west"], fake_detector("door", 100, 300, 0.5, wall="west"))
    body = r.json()
    assert body["needs_more_photos"] is True
    assert "west" in body["message"]


def test_stops_asking_after_three_extra_photos(client):
    unsure = fake_detector("door", 100, 300, 0.5, wall="west")
    for _ in range(3):
        upload(client, ["west"], unsure)
    body = upload(client, ["west"], unsure).json()   # 4 west photos = 3 asks already
    assert body["needs_more_photos"] is False
    assert "drag them into place" in body["message"]


def test_photo_exif_is_removed(client, tmp_path):
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    Image.new("RGB", (400, 300)).save(buf, format="JPEG", exif=exif)
    upload(client, ["north"], fake_detector(),
           files=[("images", ("n.jpg", buf.getvalue(), "image/jpeg"))])
    saved = Image.open(tmp_path / ROOM_ID / f"{store.get_room(ROOM_ID).photos[-1].id}.jpg")
    assert not saved.getexif()


def test_wall_count_must_match_photos(client):
    files = [("images", ("a.jpg", jpeg(), "image/jpeg")), ("images", ("b.jpg", jpeg(), "image/jpeg"))]
    r = upload(client, ["north"], fake_detector(), files=files)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_unknown_wall_is_rejected(client):
    r = upload(client, ["up"], fake_detector())
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_non_image_is_rejected_and_nothing_is_saved(client):
    before = len(store.get_room(ROOM_ID).photos)
    files = [("images", ("a.jpg", jpeg(), "image/jpeg")), ("images", ("b.txt", b"hello", "text/plain"))]
    r = upload(client, ["north", "east"], fake_detector(), files=files)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_image"
    assert len(store.get_room(ROOM_ID).photos) == before


def test_broken_image_is_rejected(client):
    files = [("images", ("a.jpg", b"not really a jpeg", "image/jpeg"))]
    r = upload(client, ["north"], fake_detector(), files=files)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_image"


def test_no_detector_yet_still_saves_the_photo(client, monkeypatch):
    monkeypatch.delenv("GHURFA_YOLO_WEIGHTS", raising=False)   # no trained model on this machine either
    before = store.get_room(ROOM_ID)
    r = upload(client, ["south"], None)
    assert r.status_code == 200
    after = store.get_room(ROOM_ID)
    assert len(after.photos) == len(before.photos) + 1
    assert after.openings == before.openings      # nothing detected, nothing changed


def test_unknown_room_is_404(client):
    app.dependency_overrides[photo_routes.detector_dep] = lambda: None
    r = client.post("/api/rooms/nope/photos", files=[("images", ("a.jpg", jpeg(), "image/jpeg"))],
                    data={"walls": ["north"]})
    assert r.status_code == 404


def test_needs_sign_in():
    r = TestClient(app).post(f"/api/rooms/{ROOM_ID}/photos",
                             files=[("images", ("a.jpg", jpeg(), "image/jpeg"))], data={"walls": ["north"]})
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# PATCH /openings
# ---------------------------------------------------------------------------


def test_user_edit_is_saved_as_confirmed(client):
    body = {"openings": [
        {"kind": "door", "wall": "south", "offset_cm": 60, "width_cm": 90, "confidence": 0.5},
        {"kind": "window", "wall": "east", "offset_cm": 120, "width_cm": 150, "confidence": 0.93},
    ]}
    r = client.patch(f"/api/rooms/{ROOM_ID}/openings", json=body)
    assert r.status_code == 200, r.text
    saved = store.get_room(ROOM_ID).openings
    assert len(saved) == 2 and all(o.confirmed for o in saved)
    assert saved[0].offset_cm == 60


def test_confirmed_openings_survive_a_new_upload(client):
    client.patch(f"/api/rooms/{ROOM_ID}/openings", json={"openings": [
        {"kind": "window", "wall": "east", "offset_cm": 120, "width_cm": 150, "confidence": 0.6}]})
    upload(client, ["east"], fake_detector("window", 300, 700, 0.95, wall="east"))   # overlaps the user's one
    windows = [o for o in store.get_room(ROOM_ID).openings if o.kind == "window"]
    assert len(windows) == 1 and windows[0].offset_cm == 120


def test_opening_past_the_wall_end_is_rejected(client):
    body = {"openings": [{"kind": "door", "wall": "east", "offset_cm": 350, "width_cm": 90, "confidence": 1}]}
    r = client.patch(f"/api/rooms/{ROOM_ID}/openings", json=body)
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# PATCH /photos/{id}/corners
# ---------------------------------------------------------------------------


def test_corners_are_saved_on_the_photo(client):
    upload(client, ["north"], fake_detector(conf=0.9))
    pid = store.get_room(ROOM_ID).photos[-1].id
    taps = [[220, 140], [760, 150], [770, 600], [215, 510]]
    r = client.patch(f"/api/rooms/{ROOM_ID}/photos/{pid}/corners", json={"corners": taps})
    assert r.status_code == 200, r.text
    assert r.json()["corners"] == taps
    saved = next(p for p in store.get_room(ROOM_ID).photos if p.id == pid)
    assert saved.corners == [tuple(c) for c in taps]


def test_corners_need_four_points_on_the_photo(client):
    upload(client, ["north"], fake_detector(conf=0.9))
    pid = store.get_room(ROOM_ID).photos[-1].id
    url = f"/api/rooms/{ROOM_ID}/photos/{pid}/corners"
    assert client.patch(url, json={"corners": [[1, 2], [3, 4]]}).status_code == 422
    far = [[0, 0], [99999, 0], [99999, 500], [0, 500]]
    assert client.patch(url, json={"corners": far}).status_code == 422
    assert client.patch(f"/api/rooms/{ROOM_ID}/photos/ph_999/corners",
                        json={"corners": [[0, 0], [9, 0], [9, 9], [0, 9]]}).status_code == 422


# ---------------------------------------------------------------------------
# GET /photos/{id}/image
# ---------------------------------------------------------------------------


def test_owner_gets_the_saved_photo(client):
    upload(client, ["north"], fake_detector(conf=0.9))
    pid = store.get_room(ROOM_ID).photos[-1].id
    r = client.get(f"/api/rooms/{ROOM_ID}/photos/{pid}/image")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8"          # a JPEG
    assert client.get(f"/api/rooms/{ROOM_ID}/photos/ph_999/image").status_code == 404


# --- the walk-around 3D: each wall's photo, straightened with its corners ---

def test_wall_texture_is_the_straightened_wall(client):
    upload(client, ["north"], fake_detector(conf=0.9))
    pid = store.get_room(ROOM_ID).photos[-1].id
    client.patch(f"/api/rooms/{ROOM_ID}/photos/{pid}/corners", json={"corners": [[220, 140], [760, 150], [770, 600], [215, 510]]})
    r = client.get(f"/api/rooms/{ROOM_ID}/walls/north/texture")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    from PIL import Image as _Image
    import io as _io
    room = store.get_room(ROOM_ID).room
    w, h = _Image.open(_io.BytesIO(r.content)).size
    assert abs(w / h - room.width_cm / room.height_cm) < 0.01          # the wall's real shape


def test_wall_without_a_photo_with_corners_is_404(client):
    assert client.get(f"/api/rooms/{ROOM_ID}/walls/west/texture").status_code == 404


# --- the walk-around 3D: each render's camera, to paint the realistic photo back onto the 3D ---

def test_render_camera_puts_the_wall_corners_where_they_were_tapped(client, tmp_path, monkeypatch):
    import numpy as np
    monkeypatch.setenv("GHURFA_RENDERS_DIR", str(tmp_path / "renders"))
    upload(client, ["north"], fake_detector(conf=0.9))
    pid = store.get_room(ROOM_ID).photos[-1].id
    taps = [[220, 140], [760, 150], [770, 600], [215, 510]]
    client.patch(f"/api/rooms/{ROOM_ID}/photos/{pid}/corners", json={"corners": taps})
    app.dependency_overrides[photo_routes.render_models_dep] = lambda: (None, None)   # offline composite
    made = client.post(f"/api/rooms/{ROOM_ID}/render?all_walls=true")
    assert made.status_code == 200 and made.json()["render"], made.text
    room = store.get_room(ROOM_ID)
    r = client.get(f"/api/rooms/{ROOM_ID}/renders/{room.renders[-1].id}/camera")
    assert r.status_code == 200, r.text
    cam = r.json()
    W, H = room.room.width_cm, room.room.height_cm
    P = np.array([(0, 0, H), (W, 0, H), (W, 0, 0), (0, 0, 0)], float)    # north wall: TL, TR, BR, BL
    X = P @ np.array(cam["R"]).T + np.array(cam["T"])
    u = cam["cx"] + cam["f"] * X[:, 0] / X[:, 2]
    v = cam["cy"] + cam["f"] * X[:, 1] / X[:, 2]
    assert np.hypot(u - [t[0] for t in taps], v - [t[1] for t in taps]).max() < 0.03 * cam["width"]
    placed = [i for i in room.items if i.is_placed]
    assert [row[0] for row in cam["layout"]] == [i.product_id for i in placed]


def test_render_camera_of_an_unknown_render_is_404(client):
    assert client.get(f"/api/rooms/{ROOM_ID}/renders/r_999/camera").status_code == 404


def test_asking_again_for_the_same_design_makes_no_second_render(client, tmp_path, monkeypatch):
    monkeypatch.setenv("GHURFA_RENDERS_DIR", str(tmp_path / "renders"))
    upload(client, ["north"], fake_detector(conf=0.9))
    calls = []

    def renderer(pasted, guide, refs, prompt):
        calls.append(1)
        return pasted

    app.dependency_overrides[photo_routes.render_models_dep] = lambda: (renderer, None)
    first = client.post(f"/api/rooms/{ROOM_ID}/render?all_walls=true")
    again = client.post(f"/api/rooms/{ROOM_ID}/render?all_walls=true")     # the tab opened again
    assert first.status_code == again.status_code == 200
    assert len(calls) == 1 and again.json()["render"]["id"] == first.json()["render"]["id"]
