"""
test_render3d.py

Owner: Person 2 (Vision)
Purpose: Tests for backend/tools/render3d.py: 3D models drawn from the room camera, depth order, shadows.
Models are small boxes made in the test; no API calls.
"""

from __future__ import annotations

import numpy as np
import pytest
import trimesh
from PIL import Image

from backend.schemas.room import Item, RoomInfo
from backend.tools import render as rt
from backend.tools import render3d as r3

ROOM = RoomInfo(type="bedroom", width_cm=400, length_cm=450, height_cm=300, qibla_deg=0)
SIZE = (800, 600)
CAM = rt.guessed_camera("north", ROOM, SIZE)


def cube_glb(tmp_path, name, size_m, colour):
    """A box model like product_to_3d makes: metres, bottom on the floor, one colour."""
    mesh = trimesh.creation.box(extents=size_m)
    mesh.apply_translation([0, size_m[1] / 2, 0])
    mesh.visual.face_colors = colour + [255]
    path = tmp_path / f"{name}.glb"
    mesh.export(path)
    return path


def item(x, y, w=100, d=60, h=80, rot=0):
    return Item(product_id="p_0005", category="table", x_cm=x, y_cm=y, rotation_deg=rot,
                w_cm=w, d_cm=d, h_cm=h, price_sar=1, reason="test")


def drawn(layer):
    return np.asarray(layer)[:, :, 3] > 0


def test_model_is_drawn_where_the_box_says(tmp_path):
    it = item(200, 100)
    glb = cube_glb(tmp_path, "t", [1.0, 0.8, 0.6], [200, 0, 0])
    layer = r3.rasterize([r3.place(it, glb)], CAM, SIZE)
    ys, xs = np.nonzero(drawn(layer))
    [b] = rt.project_items(ROOM, [it], "north", SIZE)
    x1, y1, x2, y2 = b.box
    assert xs.min() >= x1 - 2 and xs.max() <= x2 + 2 and ys.min() >= y1 - 2 and ys.max() <= y2 + 2
    assert abs((xs.min() + xs.max()) / 2 - SIZE[0] / 2) < 3          # centred item, centred in the photo


def test_near_item_hides_far_item(tmp_path):
    far_item, near_item = item(200, 60), item(200, 250)
    far = r3.place(far_item, cube_glb(tmp_path, "far", [1.0, 1.0, 0.6], [0, 0, 255]))
    near = r3.place(near_item, cube_glb(tmp_path, "near", [1.0, 1.0, 0.6], [255, 0, 0]))
    only_far = drawn(r3.rasterize([far], CAM, SIZE))
    only_near = drawn(r3.rasterize([near], CAM, SIZE))
    both = only_far & only_near                                       # pixels where they overlap
    assert both.any()
    for order in ([far, near], [near, far]):                          # drawing order must not matter
        rgb = np.asarray(r3.rasterize(order, CAM, SIZE)).astype(int)
        assert (rgb[both][:, 0] > rgb[both][:, 2]).all()              # the red near box wins everywhere


def test_rotation_turns_the_model(tmp_path):
    glb = cube_glb(tmp_path, "long", [2.0, 0.5, 0.5], [0, 200, 0])   # 200 cm wide, 50 deep
    straight = r3.place(item(200, 200, w=200, d=50), glb)
    turned = r3.place(item(200, 200, w=200, d=50, rot=90), glb)
    assert np.ptp(straight.P[:, 0]) == pytest.approx(200, abs=1)
    assert np.ptp(turned.P[:, 0]) == pytest.approx(50, abs=1) and np.ptp(turned.P[:, 1]) == pytest.approx(200, abs=1)


def test_shadow_darkens_the_floor_under_the_item():
    photo = Image.new("RGB", SIZE, (200, 200, 200))
    it = item(200, 150)
    shaded = np.asarray(r3.floor_shadows(photo, [it], CAM)).astype(int)
    [b] = rt.project_items(ROOM, [it], "north", SIZE)
    under = shaded[b.box[3] - 3, (b.box[0] + b.box[2]) // 2]
    assert under.mean() < 190 and shaded[5, 5].mean() == 200          # dark under it, untouched far away


def test_flat_items_cast_no_shadow():
    photo = Image.new("RGB", SIZE, (200, 200, 200))
    rug = item(200, 200, w=200, d=290, h=1)
    assert np.asarray(r3.floor_shadows(photo, [rug], CAM)).min() == 200


def test_composite_uses_the_3d_model_when_there_is_one(tmp_path, monkeypatch):
    it = item(200, 120)
    glb = cube_glb(tmp_path, "m", [1.0, 0.8, 0.6], [0, 0, 250])
    monkeypatch.setattr(rt, "model_file", lambda pid: glb)
    monkeypatch.setattr(rt, "front_image", lambda pid: None)
    photo = Image.new("RGB", SIZE, (220, 220, 220))
    boxes = rt.project_items(ROOM, [it], "north", SIZE)
    out = np.asarray(rt.composite_render(photo, boxes, ROOM, "north"))
    x1, y1, x2, y2 = boxes[0].box
    r, g, b = out[(y1 + y2) // 2, (x1 + x2) // 2]
    assert b > 150 and r < 100                                        # the blue model, not a labelled block


def test_model_takes_the_product_photo_colours(tmp_path):
    """A beige model of a white product comes out white; a dark model of dark wood stays dark."""
    glb = cube_glb(tmp_path, "beige", [1.0, 0.8, 0.6], [170, 150, 120])
    mesh = r3.place(item(200, 100), glb)
    white = Image.new("RGB", (200, 200), "white")
    white.paste((225, 225, 222), (40, 40, 160, 160))                     # the product, on a white background
    after = r3.match_colours(mesh, white).colour.mean(axis=0)
    assert after.min() > 200 and after.max() - after.min() < 15

    dark = Image.new("RGB", (200, 200), "white")
    dark.paste((80, 50, 35), (40, 40, 160, 160))
    assert r3.match_colours(mesh, dark).colour.mean() < 90
    assert r3.match_colours(mesh, None) is mesh
