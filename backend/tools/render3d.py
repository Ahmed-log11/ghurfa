"""
render3d.py

Owner: Person 2 (Vision)
Purpose: Draw the products' real 3D models (from ml/vision/product_to_3d.py) into the user's photo,
from the same camera as backend/tools/render.py, plus soft floor shadows.

Why: a product photo is taken from the store's angle, so pasted into the room it looks flat. The 3D
model can be drawn from the room camera's angle, so the bed shows its real depth and the nightstands
sit beside it at the right size. The image model then only has to fix light and colour.

How: a small CPU renderer (no GPU, no OpenGL, works on Windows): every triangle of every model is
projected with the same pinhole camera, filled with its texture, and a depth buffer keeps the nearest
surface, so items hide each other correctly.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from backend.schemas.room import Item, RoomInfo, Wall
from backend.tools.render import MIN_DEPTH_CM, Camera

SHADOW_DARKNESS = 0.35      # 0 = no shadow, 1 = black
WALL_SHADOW_DARKNESS = 0.3  # soft shade on the wall behind furniture that stands against it
AGAINST_WALL_CM = 15        # closer than this to the wall: counts as standing against it
ROOM_DIM_MIN = 0.55         # never dim a product below 55% of its photo's brightness


class Mesh:
    """One product model in room coordinates (cm): points P, triangles F, texture or a colour per triangle."""

    def __init__(self, points, faces, uv, texture, colour):
        self.P, self.F, self.uv, self.texture, self.colour = points, faces, uv, texture, colour


def load_glb(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None, np.ndarray]:
    """(vertices cm, faces, uv, texture RGB array, one colour per face) of a .glb file."""
    import trimesh

    m = trimesh.load(path, force="mesh")
    V, F = np.asarray(m.vertices, float) * 100, np.asarray(m.faces)
    uv, tex = None, None
    colour = np.tile([180.0, 180.0, 180.0], (len(F), 1))           # grey if the file has no colour
    vis = m.visual
    if isinstance(vis, trimesh.visual.TextureVisuals) and vis.uv is not None:
        mat = vis.material
        img = getattr(mat, "baseColorTexture", None) or getattr(mat, "image", None)
        if img is not None:
            uv, tex = np.asarray(vis.uv, float), np.asarray(img.convert("RGB"), float)
        elif getattr(mat, "baseColorFactor", None) is not None:
            colour = np.tile(np.asarray(mat.baseColorFactor[:3], float), (len(F), 1))
    elif isinstance(vis, trimesh.visual.ColorVisuals) and vis.kind is not None:
        colour = np.asarray(vis.face_colors[:, :3], float)            # coloured faces, no texture
    return V, F, uv, tex, colour


def _face_colours(m: Mesh) -> tuple[np.ndarray, np.ndarray]:
    """One colour per triangle (texture read at its middle) and how much surface each triangle has."""
    area = np.linalg.norm(np.cross(m.P[m.F[:, 1]] - m.P[m.F[:, 0]], m.P[m.F[:, 2]] - m.P[m.F[:, 0]]), axis=1)
    if m.texture is None:
        return m.colour, area
    c = m.uv[m.F].mean(axis=1)
    th, tw = m.texture.shape[:2]
    return m.texture[np.clip(((1 - c[:, 1] % 1) * (th - 1)).astype(int), 0, th - 1),
                     np.clip(((c[:, 0] % 1) * (tw - 1)).astype(int), 0, tw - 1)], area


_TO_YCC = np.array([[0.299, 0.587, 0.114], [-0.168736, -0.331264, 0.5], [0.5, -0.418688, -0.081312]])
_FROM_YCC = np.linalg.inv(_TO_YCC)


def match_colours(m: Mesh, photo: Image.Image | None, room_photo: Image.Image | None = None) -> Mesh:
    """Repaint the model with the product photo's colours.

    The 3D model's texture is guessed from one photo, so it comes out darker and often beige
    instead of white. Brightness: the model's middle brightness is moved to the photo's, and its
    spread (dark wood vs light fabric) stretched to match (middle half of the colours only, so a
    shadow or a highlight in the photo does not count). Colour: made as strong or as soft as in
    the photo (a beige model of a cream bed loses most of its yellow; white stays white). Small dark specks are smoothed first.
    room_photo: then everything is dimmed to the room's light. A product photo is lit like a studio
    (white fabric = almost pure white); in a room with softer light, white fabric should be about
    as bright as the room's white walls, not brighter.
    """
    from backend.tools.render import _cutout

    if photo is None:
        return m
    cut = np.asarray(_cutout(photo), float)
    ref = cut[..., :3][cut[..., 3] > 0] @ _TO_YCC.T
    if len(ref) < 100:
        return m
    tex = m.texture
    if tex is not None:
        tex = np.asarray(Image.fromarray(tex.astype(np.uint8)).filter(ImageFilter.MedianFilter(5)), float)
    src_rgb, area = _face_colours(Mesh(m.P, m.F, m.uv, tex, m.colour))
    src = src_rgb @ _TO_YCC.T
    w = area / area.sum()

    def quartiles(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
        order = np.argsort(values)
        return np.interp([0.25, 0.5, 0.75], np.cumsum(weights[order]), values[order])

    lo, mid, hi = quartiles(src[:, 0], w)                           # model brightness, by surface
    rlo, rmid, rhi = np.quantile(ref[:, 0], [0.25, 0.5, 0.75])      # photo brightness
    gain = float(np.clip((rhi - rlo) / max(hi - lo, 1e-6), 0.6, 1.6))
    src_sat = quartiles(np.linalg.norm(src[:, 1:], axis=1), w)[1]   # how colourful the model is
    sat = float(np.clip(np.median(np.linalg.norm(ref[:, 1:], axis=1)) / max(src_sat, 1e-6), 0.1, 1.5))
    dim = 1.0
    if room_photo is not None:                                          # walls and ceiling: the room's white
        room = np.asarray(room_photo.convert("L").resize((200, 200)), float)
        dim = float(np.clip(np.quantile(room, 0.9) / max(np.quantile(ref[:, 0], 0.9), 1), ROOM_DIM_MIN, 1.0))

    def repaint(rgb: np.ndarray) -> np.ndarray:
        ycc = rgb @ _TO_YCC.T
        ycc[..., 0] = (rmid + (ycc[..., 0] - mid) * gain) * dim
        ycc[..., 1:] *= sat
        return np.clip(ycc @ _FROM_YCC.T, 0, 255)

    return Mesh(m.P, m.F, m.uv, None if tex is None else repaint(tex), repaint(m.colour.astype(float)))


def place(item: Item, glb: Path, base_cm: float = 0.0) -> Mesh:
    """Model space (x = width, y = up, z = depth, front +z) -> the item's spot in the room.
    base_cm: how high it stands (a table lamp on a nightstand: the nightstand's height)."""
    V, F, uv, tex, colour = load_glb(glb)
    rad = math.radians(item.rotation_deg or 0)
    c, s = math.cos(rad), math.sin(rad)
    dx, dy, up = V[:, 0], V[:, 2], V[:, 1]
    P = np.stack([item.x_cm + dx * c - dy * s, item.y_cm + dx * s + dy * c, up + base_cm], axis=1)
    return Mesh(P, F, uv, tex, colour)


def rasterize(meshes: list[Mesh], cam: Camera, size: tuple[int, int]) -> Image.Image:
    """All models drawn into one transparent RGBA layer, nearest surface wins."""
    w, h = size
    zbuf = np.full((h, w), np.inf)
    rgb, alpha = np.zeros((h, w, 3)), np.zeros((h, w))
    back = -cam.R[2]                                              # from the scene towards the camera
    light = np.array([back[0] * 0.8, back[1] * 0.8, 0.6])
    light /= np.linalg.norm(light)

    for m in meshes:
        u, v, dep = cam.project(m.P)
        keep = (dep[m.F] > MIN_DEPTH_CM).all(axis=1)              # drop triangles behind the camera
        F, face_colour = m.F[keep], m.colour[keep]
        normals = np.cross(m.P[F[:, 1]] - m.P[F[:, 0]], m.P[F[:, 2]] - m.P[F[:, 0]])
        normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-9
        shade = 0.55 + 0.45 * np.abs(normals @ light)            # simple light from the camera side
        tu, tv, tz = u[F], v[F], dep[F]
        x0, x1 = np.floor(tu.min(1)).astype(int), np.ceil(tu.max(1)).astype(int)
        y0, y1 = np.floor(tv.min(1)).astype(int), np.ceil(tv.max(1)).astype(int)

        for i in np.nonzero((x1 >= 0) & (x0 < w) & (y1 >= 0) & (y0 < h))[0]:
            xa, xb, ya, yb = max(x0[i], 0), min(x1[i], w - 1), max(y0[i], 0), min(y1[i], h - 1)
            (ax, bx, qx), (ay, by, qy) = tu[i], tv[i]
            den = (by - qy) * (ax - qx) + (qx - bx) * (ay - qy)
            if xb < xa or yb < ya or abs(den) < 1e-9:
                continue
            X, Y = np.meshgrid(np.arange(xa, xb + 1) + 0.5, np.arange(ya, yb + 1) + 0.5)
            l0 = ((by - qy) * (X - qx) + (qx - bx) * (Y - qy)) / den
            l1 = ((qy - ay) * (X - qx) + (ax - qx) * (Y - qy)) / den
            l2 = 1 - l0 - l1
            inside = (l0 >= -1e-4) & (l1 >= -1e-4) & (l2 >= -1e-4)
            inv_z = l0 / tz[i, 0] + l1 / tz[i, 1] + l2 / tz[i, 2]   # perspective-correct depth
            depth = 1 / np.maximum(inv_z, 1e-12)
            sub = zbuf[ya:yb + 1, xa:xb + 1]
            win = inside & (depth < sub)
            if not win.any():
                continue
            if m.texture is not None:
                fu, fv = m.uv[F[i], 0], m.uv[F[i], 1]
                pu = (l0 * fu[0] / tz[i, 0] + l1 * fu[1] / tz[i, 1] + l2 * fu[2] / tz[i, 2]) / inv_z
                pv = (l0 * fv[0] / tz[i, 0] + l1 * fv[1] / tz[i, 1] + l2 * fv[2] / tz[i, 2]) / inv_z
                th, tw = m.texture.shape[:2]
                colour = m.texture[np.clip(((1 - pv % 1) * (th - 1)).astype(int), 0, th - 1),
                                   np.clip(((pu % 1) * (tw - 1)).astype(int), 0, tw - 1)]
            else:
                colour = np.broadcast_to(face_colour[i], inside.shape + (3,))
            sub[win] = depth[win]
            rgb[ya:yb + 1, xa:xb + 1][win] = colour[win] * shade[i]
            alpha[ya:yb + 1, xa:xb + 1][win] = 255

    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha]).astype(np.uint8), "RGBA")


def floor_shadows(photo: Image.Image, items: list[Item], cam: Camera) -> Image.Image:
    """Soft dark patches on the floor under each item, so nothing looks like it floats."""
    mask = Image.new("L", photo.size, 0)
    draw = ImageDraw.Draw(mask)
    for item in items:
        if not item.is_placed or item.h_cm <= 5:            # rugs and prayer mats: no shadow
            continue
        hw, hd = item.w_cm / 2 + 4, item.d_cm / 2 + 4
        rad = math.radians(item.rotation_deg or 0)
        c, s = math.cos(rad), math.sin(rad)
        corners = np.array([[item.x_cm + a * c - b * s, item.y_cm + a * s + b * c, 0.0]
                            for a, b in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))])
        u, v, dep = cam.project(corners)
        if (dep > MIN_DEPTH_CM).all():
            draw.polygon(list(zip(u.tolist(), v.tolist())), fill=int(255 * SHADOW_DARKNESS))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(photo.size) / 120))
    dark = Image.new("RGB", photo.size, (0, 0, 0))
    return Image.composite(dark, photo.convert("RGB"), mask)


def wall_shadows(photo: Image.Image, items: list[Item], cam: Camera, room: RoomInfo, wall: Wall) -> Image.Image:
    """A soft shade on the photographed wall around furniture that stands against it.

    Without it a headboard looks like it floats a little in front of the wall; with it, the eye
    reads "touching". Drawn before the furniture, so only the soft edge around each piece shows.
    """
    from backend.tools.render import _wall_frame

    left, right, inward = _wall_frame(wall, room)
    up = np.array([0.0, 0.0, 1.0])
    mask = Image.new("L", photo.size, 0)
    draw = ImageDraw.Draw(mask)
    for item in items:
        if not item.is_placed or item.h_cm <= 5:
            continue
        hw, hd = item.w_cm / 2, item.d_cm / 2
        rad = math.radians(item.rotation_deg or 0)
        c, s = math.cos(rad), math.sin(rad)
        foot = np.array([[item.x_cm + a * c - b * s, item.y_cm + a * s + b * c, 0.0]
                         for a, b in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))])
        if ((foot - left) @ inward).min() > AGAINST_WALL_CM:
            continue
        along = (foot - left) @ right
        a0, a1, top = along.min() - 4, along.max() + 4, item.h_cm * 0.97
        P = np.array([left + right * a0, left + right * a1, left + right * a1 + up * top, left + right * a0 + up * top])
        u, v, dep = cam.project(P)
        if (dep > MIN_DEPTH_CM).all():
            draw.polygon(list(zip(u.tolist(), v.tolist())), fill=int(255 * WALL_SHADOW_DARKNESS))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(photo.size) / 70))
    dark = Image.new("RGB", photo.size, (0, 0, 0))
    return Image.composite(dark, photo.convert("RGB"), mask)
