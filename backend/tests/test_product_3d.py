"""
test_product_3d.py

Owner: Person 2 (Vision)
Purpose: Tests for ml/vision/product_to_3d.py and the /products/{id}/model routes.
No API calls: TRELLIS and Gemini are fakes, files go to a temp folder.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone

import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import app
from backend.app.routes import models3d
from backend.app.routes.auth import current_user
from backend.schemas.api import User
from ml.vision import product_to_3d as p3d

COLUMNS = ["product_id", "name", "category", "width_cm", "depth_cm", "height_cm", "image_file", "image_url"]
NIGHTSTAND = {"product_id": "p_2008", "name": "Danabrin", "category": "nightstand", "width_cm": "64",
              "depth_cm": "43", "height_cm": "66", "image_file": "p_2008.jpg", "image_url": "https://x/p_2008.jpg"}


@pytest.fixture(autouse=True)
def catalog(tmp_path, monkeypatch):
    """A one-product catalog with two photos, in a temp folder. No API keys."""
    monkeypatch.setattr(p3d, "CATALOG_DIR", tmp_path)
    monkeypatch.setattr(p3d, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(p3d, "SEED_DIR", tmp_path / "models_seed")
    monkeypatch.delenv("FAL_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with open(tmp_path / "products.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerow(NIGHTSTAND)
    (tmp_path / "images").mkdir()
    for name in ("p_2008.jpg", "p_2008_b.jpg"):
        img = Image.new("RGB", (400, 400), "white")
        img.paste((90, 50, 30), (80, 60, 320, 360))
        img.save(tmp_path / "images" / name)
    yield tmp_path
    app.dependency_overrides.clear()
    models3d._in_progress.clear()


def fake_trellis(shape=(0.5, 0.5, 0.35)):
    """A fake TRELLIS that writes a box-shaped model with the given (x, y, z) size, and counts calls."""
    calls = []

    def generate(image, out_path, resolution=512):
        calls.append(image)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        trimesh.creation.box(extents=shape).export(out_path)
        return out_path

    return generate, calls


def size_cm(path):
    ex = trimesh.load(path, force="scene").extents * 100
    return round(ex[0]), round(ex[2]), round(ex[1])          # W, D, H


# ---------------------------------------------------------------------------
# product_to_3d
# ---------------------------------------------------------------------------


def test_scale_to_catalog_gives_the_real_size_on_the_floor(tmp_path):
    raw = tmp_path / "raw.glb"
    trimesh.creation.box(extents=(1.0, 1.0, 0.7)).export(raw)
    stretch = p3d.scale_to_catalog(raw, tmp_path / "out.glb", 64, 43, 66)
    scene = trimesh.load(tmp_path / "out.glb", force="scene")
    assert size_cm(tmp_path / "out.glb") == (64, 43, 66)
    assert abs(scene.bounds[0][1]) < 1e-6                     # bottom on the floor
    scale = (0.64 / 1.0, 0.66 / 1.0, 0.43 / 0.7)            # x, y (height), z (depth)
    assert stretch == pytest.approx(max(scale) / min(scale) - 1, abs=0.001)


def test_box_has_the_real_size_and_a_texture(catalog):
    path = p3d.fallback_box(catalog / "images" / "p_2008.jpg", catalog / "box.glb", 64, 43, 66)
    assert size_cm(path) == (64, 43, 66)
    mesh = list(trimesh.load(path, force="scene").geometry.values())[0]
    assert mesh.visual.material.baseColorTexture is not None


def test_trellis_model_is_used_when_the_shape_is_right(catalog, monkeypatch):
    gen, calls = fake_trellis()
    monkeypatch.setattr(p3d, "generate_glb", gen)
    path, kind = p3d.model_for(NIGHTSTAND)
    assert kind == "trellis" and size_cm(path) == (64, 43, 66) and len(calls) == 1


def test_wrong_shape_falls_back_to_a_box_and_is_not_tried_again(catalog, monkeypatch):
    gen, calls = fake_trellis(shape=(2.0, 0.3, 0.3))          # far too wide: stretch is huge
    monkeypatch.setattr(p3d, "generate_glb", gen)
    path, kind = p3d.model_for(NIGHTSTAND)
    assert kind == "box" and size_cm(path) == (64, 43, 66)
    assert not p3d.worth_trying_trellis("p_2008")
    p3d.upgrade_to_trellis(NIGHTSTAND)
    assert len(calls) == 1                                     # never paid twice


def test_made_models_are_reused_for_free(catalog, monkeypatch):
    gen, calls = fake_trellis()
    monkeypatch.setattr(p3d, "generate_glb", gen)
    p3d.model_for(NIGHTSTAND)
    p3d.model_for(NIGHTSTAND)
    assert len(calls) == 1


def test_box_only_can_be_upgraded_later(catalog, monkeypatch):
    path, kind = p3d.model_for(NIGHTSTAND, use_trellis=False)
    assert kind == "box" and p3d.worth_trying_trellis("p_2008")
    gen, _ = fake_trellis()
    monkeypatch.setattr(p3d, "generate_glb", gen)
    assert p3d.upgrade_to_trellis(NIGHTSTAND) == "trellis"
    assert p3d.model_kind("p_2008") == "trellis"


def test_failed_upgrade_keeps_the_box(catalog, monkeypatch):
    p3d.model_for(NIGHTSTAND, use_trellis=False)

    def broken(image, out_path, resolution=512):
        raise RuntimeError("fal is down")

    monkeypatch.setattr(p3d, "generate_glb", broken)
    assert p3d.upgrade_to_trellis(NIGHTSTAND) == "box"
    assert size_cm(catalog / "models" / "p_2008.glb") == (64, 43, 66)


@pytest.mark.parametrize("answer, expected", [("3,2", (2, 1)), ("A) 1, B) 2", (0, 1)), ("I think 9", None), ("", None)])
def test_gemini_answer_is_read_safely(catalog, monkeypatch, answer, expected):
    import httpx

    photos = [catalog / "images" / "p_2008.jpg", catalog / "images" / "p_2008_b.jpg", catalog / "images" / "p_2008.jpg"]
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    reply = {"candidates": [{"content": {"parts": [{"text": answer}]}}]}
    monkeypatch.setattr(p3d.httpx, "post",
                        lambda url, json, headers, timeout: httpx.Response(200, json=reply, request=httpx.Request("POST", url)))
    assert p3d.ask_gemini(photos) == expected


def test_gemini_choice_is_saved_and_reused(catalog, monkeypatch):
    asked = []
    monkeypatch.setattr(p3d, "ask_gemini", lambda photos: asked.append(1) or (0, 1))
    first = p3d.chosen_photos("p_2008")
    second = p3d.chosen_photos("p_2008")
    assert first["3d"].name == "p_2008.jpg" and first["box"].name == "p_2008_b.jpg"
    assert second == first and len(asked) == 1


def test_failed_gemini_choice_is_not_saved(catalog, monkeypatch):
    monkeypatch.setattr(p3d, "ask_gemini", lambda photos: None)
    p3d.chosen_photos("p_2008")
    assert not (catalog / "3d_inputs.csv").exists()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@pytest.fixture
def signed_in():
    app.dependency_overrides[current_user] = lambda: User(
        id="u_test", name="Test", email="test@example.com", created_at=datetime.now(timezone.utc))


def test_get_makes_a_free_box(catalog, monkeypatch):
    gen, calls = fake_trellis()
    monkeypatch.setattr(p3d, "generate_glb", gen)
    r = TestClient(app).get("/api/products/p_2008/model")
    assert r.status_code == 200 and r.headers["x-model-kind"] == "box"
    assert r.content[:4] == b"glTF" and calls == []           # GET never pays


def test_get_unknown_product_is_404(catalog):
    assert TestClient(app).get("/api/products/p_9999/model").status_code == 404


def test_post_needs_sign_in(catalog):
    assert TestClient(app).post("/api/products/p_2008/model").status_code == 401


def test_post_without_fal_key_starts_nothing(catalog, signed_in):
    r = TestClient(app).post("/api/products/p_2008/model")
    assert r.status_code == 200 and r.json()["upgrading"] is False


def test_post_makes_the_real_model_then_get_returns_it(catalog, monkeypatch, signed_in):
    monkeypatch.setenv("FAL_KEY", "k")
    gen, calls = fake_trellis()
    monkeypatch.setattr(p3d, "generate_glb", gen)
    client = TestClient(app)
    client.post("/api/products/p_2008/model")              # background task runs before TestClient returns
    assert len(calls) == 1
    r = client.get("/api/products/p_2008/model")
    assert r.headers["x-model-kind"] == "trellis"
    client.post("/api/products/p_2008/model")
    assert len(calls) == 1                                     # already real: not paid again


def test_post_stops_at_the_limit(catalog, monkeypatch, signed_in):
    monkeypatch.setenv("FAL_KEY", "k")
    monkeypatch.setenv("GHURFA_TRELLIS_LIMIT", "1")
    gen, calls = fake_trellis()
    monkeypatch.setattr(p3d, "generate_glb", gen)
    p3d.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    (p3d.MODELS_DIR / "p_0001.glb").write_bytes(b"glTF")            # one real model already paid for
    r = TestClient(app).post("/api/products/p_2008/model")
    body = r.json()
    assert r.status_code == 200 and calls == []                       # nothing paid
    assert body["limit_reached"] is True and body["upgrading"] is False and "limit" in body["message"]
    assert TestClient(app).get("/api/products/p_2008/model").headers["x-model-kind"] == "box"   # still a box


def test_render_pastes_the_front_photo(catalog):
    from backend.tools import render as rt

    (catalog / "3d_inputs.csv").write_text("product_id,image_3d,image_box\np_2008,p_2008.jpg,p_2008_b.jpg\n")
    Image.new("RGB", (40, 30), (0, 200, 0)).save(catalog / "images" / "p_2008_b.jpg")
    r, g, b = rt.front_image("p_2008").getpixel((0, 0))
    assert g > 180 and r < 30 and b < 30                       # the green front photo, not the main one


# --- saved models (models_seed), rugs, and reusing a paid TRELLIS answer ---

def test_seed_model_is_used_without_paying(monkeypatch):
    p3d.SEED_DIR.mkdir(parents=True)
    (p3d.SEED_DIR / "p_2008.glb").write_bytes(b"glTF")              # made on another machine
    monkeypatch.setattr(p3d, "generate_glb", lambda *a, **k: pytest.fail("TRELLIS must not be called"))
    assert p3d.model_kind("p_2008") == "trellis"
    assert not p3d.worth_trying_trellis("p_2008")
    assert (p3d.MODELS_DIR / "p_2008.glb").exists()


def test_seed_box_marker_keeps_a_failed_try_failed():
    p3d.SEED_DIR.mkdir(parents=True)
    (p3d.SEED_DIR / "p_2008.glb").write_bytes(b"glTF")
    (p3d.SEED_DIR / "p_2008.box").write_text("tried")                 # TRELLIS already failed and was paid
    assert p3d.model_kind("p_2008") == "box"
    assert not p3d.worth_trying_trellis("p_2008")
    assert p3d.trellis_used() == 1


def test_rugs_never_go_to_trellis(monkeypatch, tmp_path):
    rug = dict(NIGHTSTAND, product_id="p_0009", category="rug", height_cm="1")
    with open(tmp_path / "products.csv", "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, COLUMNS).writerow(rug)
    monkeypatch.setattr(p3d, "generate_glb", lambda *a, **k: pytest.fail("TRELLIS must not be called"))
    assert not p3d.worth_trying_trellis("p_0009")


def test_paid_raw_answer_is_reused(monkeypatch):
    calls = []

    def gen(url, out, resolution=512):
        calls.append(url)
        out.parent.mkdir(parents=True, exist_ok=True)
        trimesh.creation.box((0.45, 0.59, 0.36)).export(out)
        return out
    monkeypatch.setattr(p3d, "generate_glb", gen)
    row = p3d.load_catalog()["p_2008"]
    p3d.make_trellis(row)
    (p3d.MODELS_DIR / "p_2008.glb").unlink(missing_ok=True)
    p3d.make_trellis(row)                                             # second time: the saved _raw answer
    assert len(calls) == 1


def test_test_mode_never_starts_trellis(monkeypatch):
    monkeypatch.setenv("GHURFA_NO_SPEND", "1")
    monkeypatch.setattr(p3d, "generate_glb", lambda *a, **k: pytest.fail("TRELLIS must not be called"))
    assert not p3d.worth_trying_trellis("p_2008")
    path, kind = p3d.model_for(p3d.load_catalog()["p_2008"])       # asks for TRELLIS, gets the free box
    assert kind == "box" and path.exists()


def test_modelled_ids_counts_real_models_only():
    p3d.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    (p3d.MODELS_DIR / "p_0001.glb").write_bytes(b"glTF")              # real model
    (p3d.MODELS_DIR / "p_0002.glb").write_bytes(b"glTF")              # a box
    (p3d.MODELS_DIR / "p_0002.box").write_text("")
    (p3d.MODELS_DIR / "p_0003_raw.glb").write_bytes(b"glTF")          # TRELLIS's raw answer, not a model
    assert p3d.modelled_ids() == {"p_0001"}


def test_no_trellis_mode_makes_no_model_but_keeps_the_render(monkeypatch):
    import backend.nodes.render as node
    monkeypatch.setenv("GHURFA_NO_TRELLIS", "1")
    monkeypatch.setenv("FAL_KEY", "x")
    monkeypatch.setattr(p3d, "generate_glb", lambda *a, **k: pytest.fail("TRELLIS must not be called"))
    assert not p3d.worth_trying_trellis("p_2008")
    assert p3d.model_for(p3d.load_catalog()["p_2008"])[1] == "box"
    assert node.default_models()[0] is not None                     # fal still makes the realistic photo


def test_a_box_is_made_even_when_the_store_refuses_the_photo(monkeypatch):
    import shutil
    shutil.rmtree(p3d.CATALOG_DIR / "images", ignore_errors=True)        # no photos on this machine (the server)
    monkeypatch.setattr(p3d, "chosen_photos", lambda pid: None)

    def refused(*a, **k):
        raise p3d.httpx.HTTPStatusError("403", request=None, response=None)
    monkeypatch.setattr(p3d.httpx, "get", refused)
    path, kind = p3d.model_for(p3d.load_catalog()["p_2008"], use_trellis=False)
    assert kind == "box" and path.exists()
    size = trimesh.load(path, force="scene").extents * 100
    assert [round(v) for v in size] == [64, 66, 43]                  # W x H x D: the catalog size, exact
