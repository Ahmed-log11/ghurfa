"""
Prepare the landing images.

1. Hero furniture: cuts each piece out of its background with rembg (a local AI
   background remover), crops to the piece and saves a transparent WebP.
2. Rooms: resizes and saves a WebP.

Usage (from frontend/):
    pip install pillow numpy "rembg[cpu]"   (first run downloads a ~180 MB model)
    python scripts/prepare_images.py

Reads   public/landing/raw/hero/*.(jpg|png)   and   public/landing/raw/rooms/*.(jpg|png)
Writes  public/landing/hero/<name>.webp       and   public/landing/rooms/<name>.webp
The raw folder is git-ignored; only the WebP files are committed.
"""
from pathlib import Path
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / "public" / "landing"
RAW = ROOT / "raw"
HERO_MAX = 1400
ROOM_MAX = 1800


_session = None


def cutout(src: Path, dst: Path) -> None:
    global _session
    from rembg import new_session, remove

    if _session is None:
        _session = new_session("isnet-general-use")
    im = remove(Image.open(src).convert("RGB"), session=_session, post_process_mask=True)
    w, h = im.size
    box = im.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if box:
        pad = int(0.02 * max(w, h))
        box = (max(0, box[0] - pad), max(0, box[1] - pad), min(w, box[2] + pad), min(h, box[3] + pad))
        im = im.crop(box)
    im.thumbnail((HERO_MAX, HERO_MAX), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "WEBP", quality=88, method=6)
    print(f"hero  {src.name:28s} -> {dst.relative_to(ROOT)}  {im.size}  {dst.stat().st_size // 1024} KB")


def room(src: Path, dst: Path) -> None:
    im = Image.open(src).convert("RGB")
    im.thumbnail((ROOM_MAX, ROOM_MAX), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "WEBP", quality=80, method=6)
    print(f"room  {src.name:28s} -> {dst.relative_to(ROOT)}  {im.size}  {dst.stat().st_size // 1024} KB")


def main() -> int:
    found = 0
    for kind, fn in (("hero", cutout), ("rooms", room)):
        for src in sorted((RAW / kind).glob("*")):
            if src.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            fn(src, ROOT / kind / f"{src.stem}.webp")
            found += 1
    if not found:
        print(f"No images found under {RAW}/hero or {RAW}/rooms")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
