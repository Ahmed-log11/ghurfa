"""
test_render.py

Owner: Person 2 (Vision)
Purpose: Tests for render, run on data/rooms/sample_room.json and the mock products.
No API calls: the image model and the checker are fakes; the fal.ai request is checked against a fake HTTP answer.

Sample room: 420 cm wide (x, west -> east), 380 cm long (y, north -> south);
one photo, ph_1, of the north wall; 7 placed items (bed, 2 nightstands, wardrobe, ...);
one render already (r_1), so a new render is r_2.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops

from backend.app import store
from backend.app.main import app
from backend.app.routes import photos as photo_routes
from backend.app.routes.auth import current_user
from backend.graph.state import initial_state
from backend.nodes.render import LABEL, MAX_RETRIES, NODE, render
from backend.schemas.api import User
from backend.schemas.room import Item, Room
from backend.tools import render as rt

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
SIZE = (1200, 900)


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


@pytest.fixture(autouse=True)
def folders(tmp_path, monkeypatch):
    """A fake north-wall photo for room_01, and a temp folder for renders."""
    monkeypatch.setenv("GHURFA_UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("GHURFA_RENDERS_DIR", str(tmp_path / "renders"))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("FAL_KEY", raising=False)
    (tmp_path / "uploads" / "room_01").mkdir(parents=True)
    Image.new("RGB", SIZE, (200, 195, 185)).save(tmp_path / "uploads" / "room_01" / "ph_1.jpg")
    return tmp_path


def item(x, y, w=100, d=60, h=80, cat="table") -> Item:
    return Item(product_id="p_0005", category=cat, x_cm=x, y_cm=y, rotation_deg=0,
                w_cm=w, d_cm=d, h_cm=h, price_sar=899, reason="test")


class FakeModels:
    """Renderer + checker that pass on the given try (0 = never), counting calls."""

    def __init__(self, pass_on: int = 1, renderer_fails: bool = False):
        self.pass_on, self.renderer_fails, self.calls = pass_on, renderer_fails, 0

    def renderer(self, photo, guide, refs, prompt):
        self.calls += 1
        if self.renderer_fails:
            raise RuntimeError("API down")
        return Image.new("RGB", photo.size, (10, 10, 10))

    def checker(self, guide, image, boxes):
        return self.calls == self.pass_on, []

    @property
    def models(self):
        return self.renderer, self.checker


# ---------------------------------------------------------------------------
# Projection: layout -> boxes in the photo
# ---------------------------------------------------------------------------


def test_item_in_the_middle_is_in_the_middle_of_the_photo(room):
    [b] = rt.project_items(room.room, [item(210, 100)], "north", SIZE)
    centre = (b.box[0] + b.box[2]) / 2
    assert abs(centre - SIZE[0] / 2) < 5


def test_left_and_right_follow_the_wall_the_photo_faces(room):
    west_item = [item(80, 150)]
    [north] = rt.project_items(room.room, west_item, "north", SIZE)
    [south] = rt.project_items(room.room, west_item, "south", SIZE)
    assert (north.box[0] + north.box[2]) / 2 < SIZE[0] / 2    # facing north, west is on the left
    assert (south.box[0] + south.box[2]) / 2 > SIZE[0] / 2    # facing south, west is on the right


def test_far_items_are_smaller_and_listed_first(room):
    near, far = item(210, 250), item(210, 60)
    boxes = rt.project_items(room.room, [near, far], "north", SIZE)
    assert [b.index for b in boxes] == [1, 0]
    width = lambda b: b.box[2] - b.box[0]
    assert width(boxes[0]) < width(boxes[1])


def test_item_behind_the_camera_is_left_out(room):
    assert rt.project_items(room.room, [item(210, 375, d=10)], "north", SIZE) == []


def test_unplaced_items_are_skipped(room):
    loose = Item(product_id="p_0005", category="table", w_cm=90, d_cm=90, h_cm=42, price_sar=899, reason="x")
    assert rt.project_items(room.room, [loose], "north", SIZE) == []


def test_boxes_stay_inside_the_photo(room):
    for b in rt.project_items(room.room, room.items, "north", SIZE):
        x1, y1, x2, y2 = b.box
        assert 0 <= x1 < x2 <= SIZE[0] and 0 <= y1 < y2 <= SIZE[1]


# ---------------------------------------------------------------------------
# Prompt and check parsing
# ---------------------------------------------------------------------------


def test_prompt_lists_items_with_catalog_sizes(room):
    boxes = rt.project_items(room.room, room.items, "north", SIZE)
    prompt = rt.render_prompt(boxes, rt.product_names())
    assert "1. " in prompt and "Light oak bed frame 160x200" in prompt
    assert "168 x 212 x 105 cm" in prompt
    assert "Do NOT change the furniture" in prompt


@pytest.mark.parametrize("text, ok, missing", [
    ('{"items": [{"n": 1, "present": true, "in_box": true}, {"n": 2, "present": true, "in_box": true}]}', True, []),
    ('Sure! {"items": [{"n": 1, "present": true, "in_box": false}, {"n": 2, "present": true, "in_box": true}]}', False, [1]),
    ('{"items": [{"n": 1, "present": true, "in_box": true}]}', False, [2]),
    ("I cannot tell.", False, [1, 2]),
    # a second bed the image model added: piece 0 (rt.EXTRA); curtains listed as extra do not count
    ('{"items": [{"n": 1, "present": true, "in_box": true}, {"n": 2, "present": true, "in_box": true}], '
     '"extra": ["bed"]}', False, [0]),
    ('{"items": [{"n": 1, "present": true, "in_box": true}, {"n": 2, "present": true, "in_box": true}], '
     '"extra": ["curtains"]}', True, []),
])
def test_check_answer_is_parsed_safely(text, ok, missing):
    assert rt.parse_check(text, 2) == (ok, missing)


# ---------------------------------------------------------------------------
# The node
# ---------------------------------------------------------------------------


def test_passes_first_try_and_writes_only_renders(room, folders):
    fake = FakeModels(pass_on=1)
    out = render(initial_state(room), fake.models)
    new = out["room"]
    assert new.model_dump(exclude={"renders"}) == room.model_dump(exclude={"renders"})
    assert len(new.renders) == len(room.renders) + 1
    r = new.renders[-1]
    assert r.verified and r.source_photo == "ph_1" and r.url == "/renders/room_01/r_2.png"
    assert (folders / "renders" / "room_01" / "r_2.png").is_file()
    assert fake.calls == 1
    e = out["events"][0]
    assert (e.node, e.label) == (NODE, LABEL) and len(e.text) <= 140


def test_retries_until_the_check_passes(room):
    fake = FakeModels(pass_on=2)
    out = render(initial_state(room), fake.models)
    assert fake.calls == 2 and out["room"].renders[-1].verified


def test_stops_after_two_tries(room):
    fake = FakeModels(pass_on=0)
    out = render(initial_state(room), fake.models)
    assert fake.calls == MAX_RETRIES
    assert out["room"].renders[-1].verified is False
    assert "2 tries" in out["events"][0].text


def test_api_down_falls_back_to_the_composite(room):
    fake = FakeModels(renderer_fails=True)
    out = render(initial_state(room), fake.models)
    assert fake.calls == MAX_RETRIES
    assert out["room"].renders[-1].verified is False
    assert "simple preview" in out["events"][0].text


def test_without_a_checker_it_pays_for_one_try_only(room):
    fake = FakeModels(pass_on=0)
    out = render(initial_state(room), (fake.renderer, None))
    assert fake.calls == 1
    assert out["room"].renders[-1].verified is False and "not checked" in out["events"][0].text


def test_renderer_gets_the_pasted_image_not_the_empty_photo(room):
    seen = {}

    def renderer(pasted, guide, refs, prompt):
        seen["pasted"] = pasted
        return pasted

    render(initial_state(room), (renderer, None))
    empty = Image.new("RGB", SIZE, (200, 195, 185))
    assert seen["pasted"].size == SIZE
    assert ImageChops.difference(seen["pasted"], empty).getbbox() is not None   # something was pasted


def test_fal_request_and_answer(monkeypatch):
    import base64
    import io

    import httpx

    sent = {}
    png = io.BytesIO()
    Image.new("RGB", (8, 6), (1, 2, 3)).save(png, format="PNG")
    answer = {"images": [{"url": "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()}]}

    def fake_post(url, json, timeout, headers):
        sent.update(url=url, body=json, headers=headers)
        return httpx.Response(200, json=answer, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    out = rt.fal_render(Image.new("RGB", (20, 10)), [Image.new("RGB", (5, 5)), None], "make it real", "k123")
    assert out.size == (8, 6)
    assert sent["url"] == "https://fal.run/fal-ai/nano-banana-2/edit"
    assert sent["headers"]["Authorization"] == "Key k123"
    assert sent["body"]["prompt"] == "make it real"
    assert len(sent["body"]["image_urls"]) == 2 and sent["body"]["image_urls"][0].startswith("data:image/jpeg;base64,")


def test_without_an_api_key_it_makes_the_composite(room):
    out = render(initial_state(room), (None, None))
    assert len(out["room"].renders) == len(room.renders) + 1
    assert "simple preview" in out["events"][0].text


def test_the_design_graph_run_spends_nothing(room, monkeypatch):
    import backend.nodes.render as node
    monkeypatch.setattr(node, "default_models", lambda: (_ for _ in ()).throw(AssertionError("no image call")))
    out = render(initial_state(room))                       # how the graph calls it: no models
    assert out["room"].renders == room.renders and "Realistic photo tab" in out["events"][0].text


def test_nothing_placed_changes_nothing(room):
    loose = [i.model_copy(update={"x_cm": None, "y_cm": None, "rotation_deg": None}) for i in room.items]
    room = room.model_copy(update={"items": loose})
    out = render(initial_state(room), FakeModels().models)
    assert out["room"] is room and "nothing to render" in out["events"][0].text


def test_missing_photo_file_is_handled(room, folders):
    (folders / "uploads" / "room_01" / "ph_1.jpg").unlink()
    out = render(initial_state(room), FakeModels().models)
    assert out["room"] is room and "No room photo" in out["events"][0].text


def test_new_renders_get_new_ids(room):
    once = render(initial_state(room), FakeModels().models)["room"]
    twice = render(initial_state(once), FakeModels().models)["room"]
    assert [r.id for r in twice.renders] == ["r_1", "r_2", "r_3"]


# ---------------------------------------------------------------------------
# POST /rooms/{id}/render
# ---------------------------------------------------------------------------


def test_render_endpoint(room):
    before = store.get_room("room_01")
    app.dependency_overrides[current_user] = lambda: User(
        id="u_test", name="Test", email="test@example.com", created_at=datetime.now(timezone.utc))
    app.dependency_overrides[photo_routes.render_models_dep] = lambda: FakeModels().models
    try:
        r = TestClient(app).post("/api/rooms/room_01/render")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["render"]["verified"] is True and body["message"]
        assert len(store.get_room("room_01").renders) == len(before.renders) + 1
        img = TestClient(app).get(f"/api/rooms/room_01/renders/{body['render']['id']}/image")
        assert img.status_code == 200 and img.content[:4] == b"\x89PNG"            # the owner sees the render
        assert TestClient(app).get("/api/rooms/room_01/renders/r_999/image").status_code == 404
    finally:
        store.save_room(before)
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Camera from the wall's 4 corners (screen 2 taps)
# ---------------------------------------------------------------------------


def sample_room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


def _true_camera(room, size):
    """A phone that is NOT where the guess puts it: off to the side, lower, turned, wider lens."""
    import math
    import numpy as np
    guess = rt.guessed_camera("north", room, size)
    yaw, pitch = math.radians(12), math.radians(8)
    turn = np.array([[math.cos(yaw), 0, -math.sin(yaw)], [0, 1, 0], [math.sin(yaw), 0, math.cos(yaw)]])
    tilt = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    R = tilt @ turn @ guess.R
    eye = np.array([room.width_cm * 0.35, room.length_cm * 0.8, 120.0])
    f = (max(size) / 2) / math.tan(math.radians(85) / 2)
    return rt.Camera(R, -R @ eye, f, size[0] / 2, size[1] / 2)


def _wall_corners(cam, room):
    import numpy as np
    W, H = room.width_cm, room.height_cm
    u, v, _ = cam.project(np.array([(0, 0, H), (W, 0, H), (W, 0, 0), (0, 0, 0)], float))
    return list(zip(u.tolist(), v.tolist()))


def test_corners_give_back_the_real_camera():
    import numpy as np
    room = sample_room()
    true = _true_camera(room.room, SIZE)
    cam = rt.camera_from_corners(_wall_corners(true, room.room), "north", room.room, SIZE)
    assert cam is not None
    pts = np.array([(50, 30, 0), (300, 100, 75), (200, 250, 0), (380, 20, 200)], float)
    u1, v1, _ = true.project(pts)
    u2, v2, _ = cam.project(pts)
    assert np.abs(u1 - u2).max() < 2 and np.abs(v1 - v2).max() < 2
    assert abs(cam.f - true.f) / true.f < 0.02


def test_item_boxes_follow_the_corners_not_the_guess():
    room = sample_room()
    true = _true_camera(room.room, SIZE)
    corners = _wall_corners(true, room.room)
    it = item(210, 100)
    [guessed] = rt.project_items(room.room, [it], "north", SIZE)
    [real] = rt.project_items(room.room, [it], "north", SIZE, corners)
    import numpy as np
    P = np.array([(x, y, z) for x, y in rt._corners(it) for z in (0.0, it.h_cm)])
    u, v, _ = true.project(P)
    expect = (int(u.min()), int(v.min()), int(u.max()), int(v.max()))
    assert all(abs(a - b) <= 2 for a, b in zip(real.box, expect))
    assert guessed.box != real.box


def test_nonsense_corners_fall_back_to_the_guess():
    room = sample_room()
    crossed = [(100, 100), (700, 500), (700, 100), (100, 500)]          # a bow tie, not a wall
    assert rt.camera_from_corners(crossed, "north", room.room, SIZE) is None
    cam = rt.camera("north", room.room, SIZE, crossed)
    guess = rt.guessed_camera("north", room.room, SIZE)
    assert (cam.R == guess.R).all() and (cam.T == guess.T).all()


def test_corners_work_for_every_wall():
    import numpy as np
    room = sample_room()
    for wall in ("north", "east", "south", "west"):
        import math
        true = rt.guessed_camera(wall, room.room, SIZE)
        true.f *= 0.8                                                     # a wider lens than the guess
        yaw = math.radians(15)                                            # and turned a little
        true.R = np.array([[math.cos(yaw), 0, -math.sin(yaw)], [0, 1, 0],
                           [math.sin(yaw), 0, math.cos(yaw)]]) @ true.R
        left, right, _ = rt._wall_frame(wall, room.room)
        across, H = room.room.wall_length(wall), room.room.height_cm
        up = np.array([0, 0, 1.0])
        P = [left + up * H, left + right * across + up * H, left + right * across, left]
        u, v, _ = true.project(np.array(P))
        cam = rt.camera_from_corners(list(zip(u, v)), wall, room.room, SIZE)
        assert cam is not None, wall
        assert abs(cam.f - true.f) / true.f < 0.02, wall


def test_straight_on_photo_still_puts_the_wall_in_the_right_place():
    import numpy as np
    room = sample_room()
    true = rt.guessed_camera("north", room.room, SIZE)
    true.T = true.T + np.array([0, 0, -60.0])                             # 60 cm closer than the guess
    corners = _wall_corners(true, room.room)
    cam = rt.camera_from_corners(corners, "north", room.room, SIZE)
    assert cam is not None
    back = _wall_corners(cam, room.room)
    assert max(abs(a - b) for p, q in zip(corners, back) for a, b in zip(p, q)) < 1


def test_retry_is_told_what_was_missing(room):
    prompts = []

    def renderer(photo, guide, refs, prompt):
        prompts.append(prompt)
        return Image.new("RGB", photo.size, (10, 10, 10))

    out = render(initial_state(room), (renderer, lambda guide, img, boxes: (False, [1])))
    assert len(prompts) == 2
    assert "missing or moved" not in prompts[0] and "missing or moved: 1 (" in prompts[1]
    assert out["room"].renders[-1].verified is False


def test_small_piece_missing_does_not_fail_the_check(room, monkeypatch):
    import backend.nodes.render as node
    monkeypatch.setattr(node, "SMALL_BOX", 2.0)          # every box counts as small
    calls = []
    out = render(initial_state(room), (lambda *a: calls.append(1) or Image.new("RGB", a[0].size),
                                       lambda guide, img, boxes: (False, [1])))
    assert len(calls) == 1 and out["room"].renders[-1].verified


def test_prompt_says_where_each_piece_is():
    from backend.tools.render import ItemBox, render_prompt
    from backend.schemas.room import Item
    item = Item(product_id="p_0001", category="bed", w_cm=160, d_cm=200, h_cm=100, price_sar=1, x_cm=100, y_cm=100, reason="x")
    text = render_prompt([ItemBox(0, item, (0, 0, 100, 100), 300.0)], {}, size=(1000, 800))
    assert "far left of the photo" in text and "all 1 pieces" in text


def test_a_bed_comes_out_made_with_a_duvet_and_pillows():
    from backend.tools.render import BED_MADE, ItemBox, render_prompt
    from backend.schemas.room import Item
    bed = Item(product_id="p_0001", category="bed", w_cm=160, d_cm=200, h_cm=100, price_sar=1, x_cm=100, y_cm=100, reason="x")
    chair = bed.model_copy(update={"category": "seating"})
    assert BED_MADE in render_prompt([ItemBox(0, bed, (0, 0, 100, 100), 300.0)], {}, size=(1000, 800))
    assert BED_MADE not in render_prompt([ItemBox(0, chair, (0, 0, 100, 100), 300.0)], {}, size=(1000, 800))


def test_a_lamp_on_a_nightstand_is_drawn_at_the_nightstand_height():
    from backend.schemas.room import Item, RoomInfo
    from backend.tools.render import stand_heights
    room_info = RoomInfo(type="bedroom", width_cm=350, length_cm=450, height_cm=280, qibla_deg=244)
    stand = Item(product_id="p_0002", category="nightstand", w_cm=45, d_cm=36, h_cm=59, price_sar=1,
                 x_cm=23, y_cm=67, rotation_deg=270, reason="x")
    lamp = Item(product_id="p_0003", category="lighting", w_cm=14, d_cm=14, h_cm=23, price_sar=1,
                x_cm=23, y_cm=67, rotation_deg=270, reason="x")
    floor_lamp = Item(product_id="p_0004", category="lighting", w_cm=30, d_cm=30, h_cm=160, price_sar=1,
                      x_cm=300, y_cm=20, rotation_deg=0, reason="x")
    assert stand_heights(room_info, [stand, lamp, floor_lamp]) == [0.0, 59.0, 0.0]


def test_facing_says_where_a_bed_headboard_is():
    from backend.schemas.room import Item, RoomInfo
    from backend.tools.render import camera, facing
    info = RoomInfo(type="bedroom", width_cm=350, length_cm=450, height_cm=280, qibla_deg=244)
    cam = camera("north", info, (900, 690))
    # rotation 90: the foot points west, so the headboard is on the east wall: the right of a north photo
    side = Item(product_id="p_0006", category="bed", w_cm=160, d_cm=200, h_cm=100, price_sar=1,
                x_cm=250, y_cm=200, rotation_deg=90, reason="x")
    assert "headboard on the right" in facing(cam, side)
    # rotation 0: the foot points south, towards the phone
    front = side.model_copy(update={"x_cm": 175, "y_cm": 110, "rotation_deg": 0})
    assert "faces the camera" in facing(cam, front)


def test_pieces_with_a_3d_model_get_no_studio_photo(room, monkeypatch):
    import backend.nodes.render as node
    monkeypatch.setattr(node.rt, "model_file", lambda pid: "x.glb")
    monkeypatch.setattr(node.rt, "composite_render", lambda img, *a, **k: img)   # no real model to draw here
    sent = []

    def renderer(photo, guide, refs, prompt):
        sent.append((refs, prompt))
        return Image.new("RGB", photo.size, (10, 10, 10))

    render(initial_state(room), (renderer, None))
    refs, prompt = sent[0]
    assert refs == [] and "Already drawn from its 3D model" in prompt and "never copy it" in prompt


def test_when_the_image_model_keeps_adding_furniture_the_exact_preview_is_shown(room):
    out = render(initial_state(room), (lambda *a: Image.new("RGB", a[0].size, (10, 10, 10)),
                                       lambda guide, img, boxes: (False, [rt.EXTRA, 1])))
    assert "exact preview" in out["events"][0].text
    assert out["room"].renders[-1].verified is False


def test_test_mode_spends_nothing(monkeypatch):
    import backend.nodes.render as node
    monkeypatch.setenv("GHURFA_NO_SPEND", "1")
    monkeypatch.setenv("FAL_KEY", "x")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert node.default_models() == (None, None)          # no image model, no checker: the free exact preview


def test_a_piece_behind_the_photographer_is_left_out():
    from backend.schemas.room import Item, RoomInfo
    from backend.tools.render import project_items
    info = RoomInfo(type="bedroom", width_cm=350, length_cm=450, height_cm=280, qibla_deg=244)
    # photo of the north wall; the wardrobe stands against the south wall, where the phone is
    wardrobe = Item(product_id="p_0005", category="wardrobe", w_cm=192, d_cm=53, h_cm=210, price_sar=1,
                    x_cm=101, y_cm=418.5, rotation_deg=180, reason="x")
    bed = Item(product_id="p_0006", category="bed", w_cm=160, d_cm=200, h_cm=100, price_sar=1,
               x_cm=175, y_cm=110, rotation_deg=0, reason="x")
    shown = [b.item.category for b in project_items(info, [wardrobe, bed], "north", (900, 690))]
    assert shown == ["bed"]


def test_a_bed_seen_from_its_foot_shows_with_its_nightstands():
    from backend.schemas.room import Item, RoomInfo
    from backend.tools.render import project_items
    info = RoomInfo(type="bedroom", width_cm=350, length_cm=450, height_cm=280, qibla_deg=244)
    # photo of the north wall; the bed's headboard is on it, so the bed runs towards the phone and fills
    # most of the photo: it must still be in it, between its two nightstands
    bed = Item(product_id="p_0006", category="bed", w_cm=180, d_cm=210, h_cm=110, price_sar=1,
               x_cm=175, y_cm=110, rotation_deg=180, reason="x")
    stands = [Item(product_id="p_0007", category="nightstand", w_cm=45, d_cm=36, h_cm=59, price_sar=1,
                   x_cm=x, y_cm=23, rotation_deg=180, reason="x") for x in (55, 295)]
    shown = sorted(b.item.category for b in project_items(info, [bed, *stands], "north", (400, 300)))
    assert shown == ["bed", "nightstand", "nightstand"]


# --- the 360 view: one realistic photo per wall, and curtains on every window ---

def test_all_walls_makes_one_render_per_wall_photo(room, tmp_path, monkeypatch):
    import backend.nodes.render as node
    walls = ["west", "north"]                      # out of order on purpose: the result goes north, east, south, west
    photos = []
    for k, w in enumerate(walls):
        path = tmp_path / f"ph_{k}.jpg"
        Image.new("RGB", (400, 300), (200, 200, 200)).save(path)
        photos.append(room.photos[0].model_copy(update={"id": f"ph_{k + 1}", "wall": w}))
    room = room.model_copy(update={"photos": photos})
    monkeypatch.setattr(node, "photo_path", lambda p: tmp_path / f"ph_{int(p.id[3:]) - 1}.jpg")
    out = render(initial_state(room), (None, None), all_walls=True)
    renders = out["room"].renders[len(room.renders):]                   # the sample room has one already
    assert [r.source_photo for r in renders] == ["ph_2", "ph_1"]          # north first, then west
    assert "2 sides" in out["events"][0].text


def test_curtains_are_made_by_the_image_model_on_a_rod_above_the_window():
    from backend.tools.render import CURTAINS, ItemBox, render_prompt
    from backend.schemas.room import Item
    bed = Item(product_id="p_0001", category="bed", w_cm=160, d_cm=200, h_cm=100, price_sar=1, x_cm=100, y_cm=100, reason="x")
    text = render_prompt([ItemBox(0, bed, (0, 0, 100, 100), 300.0)], {}, size=(1000, 800))
    assert CURTAINS in text and "above the top of the window" in CURTAINS and "exactly two" in CURTAINS


def test_a_piece_a_little_off_keeps_the_realistic_photo(room):
    real = Image.new("RGB", SIZE, (10, 200, 10))                     # what the image model made
    out = render(initial_state(room), (lambda pasted, guide, refs, prompt: real.resize(pasted.size),
                                       lambda guide, img, boxes: (False, [1])))
    r = out["room"].renders[-1]
    assert r.verified is False and "exact preview" not in out["events"][0].text
    from backend.nodes.render import renders_dir
    saved = Image.open(renders_dir() / room.id / f"{r.id}.png")
    assert saved.convert("RGB").getpixel((5, 5)) == (10, 200, 10)       # the realistic try, not the 3D drawing


def test_added_furniture_fails_the_check_even_with_small_pieces(room, monkeypatch):
    import backend.nodes.render as node
    monkeypatch.setattr(node, "SMALL_BOX", 2.0)          # every box counts as small, an added bed still fails
    prompts = []
    out = render(initial_state(room), (lambda pasted, guide, refs, prompt: prompts.append(prompt) or Image.new("RGB", pasted.size),
                                       lambda guide, img, boxes: (False, [rt.EXTRA])))
    assert len(prompts) == MAX_RETRIES and "Do not add any furniture" in prompts[1]
    assert out["room"].renders[-1].verified is False
    assert "exact preview" in out["events"][0].text                 # the exact 3D drawing is kept instead


def test_renders_are_kept_next_to_the_photos(monkeypatch, tmp_path):
    import backend.nodes.render as node
    monkeypatch.delenv("GHURFA_RENDERS_DIR", raising=False)
    monkeypatch.setenv("GHURFA_UPLOADS_DIR", str(tmp_path))
    assert node.renders_dir() == tmp_path / "_renders"


# --- the 360 view in one image call: the walls in a 2 x 2 grid ---

def test_grid_gives_each_photo_back_even_at_another_size():
    colours = [(200, 0, 0), (0, 200, 0), (0, 0, 200)]
    photos = [Image.new("RGB", (800, 600), c) for c in colours]
    tile = rt.grid_tile(photos[0])
    grid = rt.make_grid(photos, tile)
    assert grid.getpixel((grid.width - 5, grid.height - 5)) == rt.GRID_EMPTY      # no 4th photo: grey
    back = grid.resize((2048, round(2048 * grid.height / grid.width)))           # the image model's 2K answer
    parts = rt.split_grid(back, 3, tile, [p.size for p in photos])
    for part, c in zip(parts, colours):
        assert part.size == (800, 600)
        assert all(abs(a - b) < 8 for a, b in zip(part.getpixel((400, 300)), c))


def _four_walls(room, tmp_path, monkeypatch):
    import backend.nodes.render as node
    photos = []
    for k, w in enumerate(["north", "east", "south", "west"]):
        Image.new("RGB", (400, 300), (200, 200, 200)).save(tmp_path / f"ph_{k}.jpg")
        photos.append(room.photos[0].model_copy(update={"id": f"ph_{k + 1}", "wall": w}))
    monkeypatch.setattr(node, "photo_path", lambda p: tmp_path / f"ph_{int(p.id[3:]) - 1}.jpg")
    return room.model_copy(update={"photos": photos})


def test_all_walls_cost_one_image_call(room, tmp_path, monkeypatch):
    room = _four_walls(room, tmp_path, monkeypatch)
    calls = []

    def renderer(grid, guide, refs, prompt):
        calls.append(prompt)
        return grid.resize((grid.width * 2, grid.height * 2))

    out = render(initial_state(room), (renderer, lambda guide, img, boxes: (True, [])), all_walls=True)
    renders = out["room"].renders[len(room.renders):]
    assert len(calls) == 1 and len(renders) == 4 and all(r.verified for r in renders)
    assert "Photo 4, bottom-right of the grid (looking at the west wall)" in calls[0]


def test_a_wall_that_fails_tries_the_grid_once_more_and_keeps_its_best(room, tmp_path, monkeypatch):
    room = _four_walls(room, tmp_path, monkeypatch)
    calls = []
    answers = iter([(False, [rt.EXTRA])] + [(True, [])] * 20)           # the first wall checked adds a bed once

    def renderer(grid, guide, refs, prompt):
        calls.append(prompt)
        return grid

    render(initial_state(room), (renderer, lambda guide, img, boxes: next(answers)), all_walls=True)
    assert len(calls) == 2 and "do not add any furniture" in calls[1]


def test_the_walls_of_one_room_always_come_from_the_same_try(room, tmp_path, monkeypatch):
    import backend.nodes.render as node
    from backend.nodes.render import renders_dir
    monkeypatch.setattr(node, "SMALL_BOX", 0.0)                 # every piece counts in the check
    room = _four_walls(room, tmp_path, monkeypatch)
    calls = []
    colours = iter([(200, 0, 0), (0, 0, 200)])                 # try 1 comes back red, try 2 blue
    checks = []

    def renderer(grid, guide, refs, prompt):
        calls.append(1)
        return Image.new("RGB", grid.size, next(colours))

    def checker(guide, img, boxes):
        # try 1: one wall has a piece a little off; try 2: two walls do. Try 1 is better: all four walls from it
        checks.append(1)
        bad = {1} if len(checks) <= 4 else {1, 2}
        return (False, [1]) if len(checks) % 4 in bad else (True, [])

    out = render(initial_state(room), (renderer, checker), all_walls=True)
    made = out["room"].renders[len(room.renders):]
    seen = {Image.open(renders_dir() / room.id / f"{r.id}.png").convert("RGB").getpixel((5, 5)) for r in made}
    assert len(calls) == 2 and seen == {(200, 0, 0)}           # two tries, never a mix of red and blue walls


def test_a_cut_off_piece_is_never_drawn_twice():
    from backend.tools.render import ONCE, ItemBox, grid_prompt, render_prompt
    from backend.schemas.room import Item
    bed = Item(product_id="p_0001", category="bed", w_cm=160, d_cm=200, h_cm=100, price_sar=1, x_cm=100, y_cm=100, reason="x")
    box = ItemBox(0, bed, (0, 0, 100, 100), 300.0)
    assert ONCE in render_prompt([box], {}, size=(1000, 800))
    assert ONCE in grid_prompt(["north", "east"], [[box], []], {}, [(1000, 800)] * 2, [[""]], [[None]])


def test_wardrobe_beside_the_photographer_is_left_out():
    """A 4 x 3.8 m bedroom: bed headboard on the east wall, wardrobe against the west wall near the north corner.
    The east wall's photo is taken from the west wall, right beside the wardrobe: it is left out (it filled
    half the photo), the bed is not, and both stand against their wall in the prompt."""
    from backend.schemas.room import RoomInfo
    room = RoomInfo.model_validate({"type": "bedroom", "width_cm": 400, "length_cm": 380, "height_cm": 280,
                                    "qibla_deg": 0})
    bed = Item.model_validate({"product_id": "p_0001", "category": "bed", "w_cm": 212, "d_cm": 225, "h_cm": 153,
                               "x_cm": 287.5, "y_cm": 190, "rotation_deg": 90, "price_sar": 1, "reason": "x"})
    wardrobe = Item.model_validate({"product_id": "p_0002", "category": "wardrobe", "w_cm": 118, "d_cm": 64,
                                    "h_cm": 190, "x_cm": 32, "y_cm": 80, "rotation_deg": 270, "price_sar": 1,
                                    "reason": "x"})
    items = [bed, wardrobe]
    shown = [b.item.category for b in rt.project_items(room, items, "east", (1024, 768))]
    assert shown == ["bed"] and rt.left_out(room, items, "east", (1024, 768)) == [1]
    assert "wardrobe" in [b.item.category for b in rt.project_items(room, items, "north", (1024, 768))]
    assert rt.against_wall(bed, room) and rt.against_wall(wardrobe, room)
    cam = rt.camera("east", room, (1024, 768), None)
    assert "headboard flat against the wall" in rt.facing(cam, bed, 0.0, room)
    # the bed stays even when its foot comes right up to the phone (only standing on it leaves it out)
    near = bed.model_copy(update={"x_cm": 130.0})
    for cam_wall in ("east", "north", "south"):
        c = rt.camera(cam_wall, room, (1024, 768), None)
        assert not rt.beside_photographer(c, near)


def test_grey_share_spots_a_wall_painted_as_an_empty_square():
    grey = Image.new("RGB", (400, 300), rt.GRID_EMPTY)
    photo = Image.new("RGB", (400, 300), (230, 220, 200))
    half = photo.copy()
    half.paste(grey.crop((0, 0, 400, 200)), (0, 100))
    assert rt.grey_share(grey) > 0.95 and rt.grey_share(photo) == 0 and rt.grey_share(half) > 0.6
