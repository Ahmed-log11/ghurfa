"""
test_detection_camera.py

Owner: Person 2 (Vision)
Purpose: With the wall corners from screen 2, boxes land on the wall they are really on
(a photo of the north wall also shows the side walls), at their real width.
"""

import math

import numpy as np

from backend.schemas.room import RoomInfo
from backend.tools import render as rt
from backend.tools.detection import Detection, MapOpeningsIn, PhotoDetections, map_openings_to_walls

ROOM = RoomInfo(type="bedroom", width_cm=370, length_cm=450, height_cm=300, qibla_deg=0)
SIZE = (1000, 750)


def phone():
    """A phone in the room looking at the north wall, a little turned, wide lens."""
    cam = rt.guessed_camera("north", ROOM, SIZE)
    yaw = math.radians(8)
    cam.R = np.array([[math.cos(yaw), 0, -math.sin(yaw)], [0, 1, 0], [math.sin(yaw), 0, math.cos(yaw)]]) @ cam.R
    cam.T = -cam.R @ np.array([185.0, 420.0, 140.0])
    cam.f *= 0.6
    return cam


def box(cam, pts):
    u, v, _ = cam.project(np.array(pts, float))
    return float(u.min()), float(v.min()), float(u.max()), float(v.max())


def corners(cam):
    W, H = ROOM.width_cm, ROOM.height_cm
    u, v, _ = cam.project(np.array([(0, 0, H), (W, 0, H), (W, 0, 0), (0, 0, 0)], float))
    return list(zip(u.tolist(), v.tolist()))


def test_side_wall_door_and_back_wall_window_land_on_their_real_walls():
    cam = phone()
    door = box(cam, [(0, y, z) for y in (100, 190) for z in (0, 210)])       # on the west wall
    window = box(cam, [(x, 0, z) for x in (150, 250) for z in (100, 220)])   # on the north wall
    photo = PhotoDetections(
        photo_id="ph_1", wall="north", image_width_px=SIZE[0], image_height_px=SIZE[1], corners=corners(cam),
        detections=[Detection(kind="door", x1=door[0], y1=door[1], x2=door[2], y2=door[3], confidence=0.9),
                    Detection(kind="window", x1=window[0], y1=window[1], x2=window[2], y2=window[3], confidence=0.9)])
    out = map_openings_to_walls.fn(MapOpeningsIn(room=ROOM, photos=[photo]))
    got = {o.kind: o for o in out.openings}
    assert got["door"].wall == "west"
    assert abs(got["door"].offset_cm - 100) < 20 and abs(got["door"].width_cm - 90) < 25
    assert got["window"].wall == "north"
    assert abs(got["window"].offset_cm - 150) < 10 and abs(got["window"].width_cm - 100) < 10


def test_without_corners_the_old_way_is_used():
    photo = PhotoDetections(photo_id="ph_1", wall="north", image_width_px=1000,
                            detections=[Detection(kind="window", x1=400, y1=100, x2=600, y2=300, confidence=0.9)])
    [o] = map_openings_to_walls.fn(MapOpeningsIn(room=ROOM, photos=[photo])).openings
    assert o.wall == "north" and o.offset_cm == 148.0 and o.width_cm == 74.0
