"""
embed_catalog.py

Owner: Shaden (Products)
Purpose: CLIP vectors for every catalog product (image + text), saved next to the catalog so
the backend can read them without torch.

Run (needs backend/requirements-ml.txt, about 4 minutes on CPU for the whole catalog):
    python -m ml.products.embed_catalog                # data/catalog/products.csv
    python -m ml.products.embed_catalog --force        # re-embed everything
    python -m ml.products.embed_catalog --catalog data/catalog/mock_products.csv

What it writes (data/catalog/, committed; the images themselves are not):
- clip_embeddings.json  model id, dims, product ids, image count and fingerprint per product
- clip_embeddings.f16   float16 rows: image vectors first, then text vectors, same order as ids

How each product is embedded:
- image: the main image (catalog `image_file`) and any extra angles (p_XXXX_b.jpg, _c, ...)
  are embedded and averaged, then L2-normalised. Same model and code path as the user's
  taste vector (ml/taste/style_dna.py: CLIP_MODEL_ID, ClipEmbedder), so they are comparable.
- text: "<name>, <category>" through CLIP's text encoder, L2-normalised.
- tone: colour of the piece in its main photo, ignoring the white background:
  lightness 0 (black) .. 1 (white) and warmth -1 (blue) .. 1 (orange/wood). Whole-photo CLIP
  similarity follows shape more than colour, so wood-tone matching uses this instead.
  None when the photo has almost no white background (a room shot) or almost no product.
- Products with no image file are reported and left out.
- Re-runs reuse a product's vectors while its images and name are unchanged (fingerprint),
  so adding products to the catalog only embeds the new ones.

Reading the vectors (no torch, no numpy): load_embeddings() -> CatalogEmbeddings.
TODO (pgvector): move these into Postgres when the taste vectors move there (backend/tools/taste.py).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import re
import struct
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Protocol

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:  # `python ml/products/embed_catalog.py` works too
    sys.path.insert(0, str(REPO_ROOT))

from backend.tools.catalog import Catalog, Product, catalog_path, load_catalog_file  # noqa: E402

IMAGES_DIR = REPO_ROOT / "data" / "catalog" / "images"
OUT_BASE = REPO_ROOT / "data" / "catalog" / "clip_embeddings"   # .json + .f16
BATCH = 32
FORMAT_VERSION = 1

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The stored vectors
# ---------------------------------------------------------------------------


def normalise(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def mean_vector(vectors: list[list[float]]) -> list[float]:
    return normalise([sum(col) / len(vectors) for col in zip(*vectors)])


Tone = tuple[float, float]   # (lightness 0..1, warmth -1..1)

BACKGROUND_MIN = 235         # a pixel whose darkest channel is above this counts as background
TONE_FOREGROUND = (0.03, 0.92)  # outside this share of product pixels, the photo can't be read


def image_tone(data: bytes) -> Tone | None:
    """Median lightness and mean warmth of the non-white pixels of a product photo."""
    import io

    from PIL import Image, ImageChops, ImageStat

    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((160, 160))
    r, g, b = im.split()
    darkest = ImageChops.darker(ImageChops.darker(r, g), b)
    mask = darkest.point(lambda v: 255 if v <= BACKGROUND_MIN else 0)
    share = sum(mask.histogram()[255:]) / (im.width * im.height)
    if not TONE_FOREGROUND[0] <= share <= TONE_FOREGROUND[1]:
        return None
    hist = im.convert("L").histogram(mask=mask)
    half, seen, median = sum(hist) / 2, 0, 0
    for value, n in enumerate(hist):
        seen += n
        if seen >= half:
            median = value
            break
    mr, _, mb = ImageStat.Stat(im, mask=mask).mean
    return round(median / 255, 3), round((mr - mb) / 255, 3)


@dataclass
class CatalogEmbeddings:
    model_id: str
    dims: int
    ids: list[str] = field(default_factory=list)
    image: list[list[float]] = field(default_factory=list)
    text: list[list[float]] = field(default_factory=list)
    n_images: list[int] = field(default_factory=list)
    fingerprints: list[str] = field(default_factory=list)
    tones: list[Tone | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._index = {pid: i for i, pid in enumerate(self.ids)}
        if not self.tones:
            self.tones = [None] * len(self.ids)

    def __contains__(self, product_id: str) -> bool:
        return product_id in self._index

    def __len__(self) -> int:
        return len(self.ids)

    def image_vector(self, product_id: str) -> list[float] | None:
        i = self._index.get(product_id)
        return None if i is None else self.image[i]

    def text_vector(self, product_id: str) -> list[float] | None:
        i = self._index.get(product_id)
        return None if i is None else self.text[i]

    def tone(self, product_id: str) -> Tone | None:
        i = self._index.get(product_id)
        return None if i is None else self.tones[i]

    def fingerprint(self, product_id: str) -> str | None:
        i = self._index.get(product_id)
        return None if i is None else self.fingerprints[i]

    def save(self, base: Path = OUT_BASE) -> tuple[Path, Path]:
        meta_path, data_path = base.with_suffix(".json"), base.with_suffix(".f16")
        rows = self.image + self.text
        if any(len(r) != self.dims for r in rows):
            raise ValueError("every vector must have `dims` values")
        data_path.write_bytes(struct.pack(f"<{len(rows) * self.dims}e", *(x for r in rows for x in r)))
        meta = {"format": FORMAT_VERSION, "model_id": self.model_id, "dims": self.dims,
                "ids": self.ids, "n_images": self.n_images, "fingerprints": self.fingerprints,
                "tones": [None if t is None else list(t) for t in self.tones]}
        meta_path.write_text(json.dumps(meta, separators=(",", ":")) + "\n", encoding="utf-8")
        return meta_path, data_path

    @classmethod
    def load(cls, base: Path = OUT_BASE) -> CatalogEmbeddings:
        meta = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
        if meta.get("format") != FORMAT_VERSION:
            raise ValueError(f"unknown embeddings format {meta.get('format')!r}")
        n, d = len(meta["ids"]), meta["dims"]
        raw = base.with_suffix(".f16").read_bytes()
        if len(raw) != 2 * n * d * 2:
            raise ValueError("embeddings data does not match its index (re-run embed_catalog)")
        flat = struct.unpack(f"<{2 * n * d}e", raw)
        rows = [list(flat[i * d:(i + 1) * d]) for i in range(2 * n)]
        tones = [None if t is None else (t[0], t[1]) for t in meta.get("tones", [None] * n)]
        return cls(model_id=meta["model_id"], dims=d, ids=meta["ids"], image=rows[:n],
                   text=rows[n:], n_images=meta["n_images"], fingerprints=meta["fingerprints"],
                   tones=tones)


@lru_cache(maxsize=4)
def _load_cached(base: str, mtime: float) -> CatalogEmbeddings:
    return CatalogEmbeddings.load(Path(base))


def load_embeddings(base: Path = OUT_BASE) -> CatalogEmbeddings | None:
    """The saved vectors (cached until the file changes), or None if not built yet."""
    data = base.with_suffix(".f16")
    if not data.is_file() or not base.with_suffix(".json").is_file():
        return None
    return _load_cached(str(base), data.stat().st_mtime)


# ---------------------------------------------------------------------------
# Building them
# ---------------------------------------------------------------------------


class Embedder(Protocol):
    model_id: str

    def embed_images(self, images: list[bytes]) -> list[list[float]]: ...
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


def product_images(product: Product, images_dir: Path = IMAGES_DIR) -> list[Path]:
    """Main image first, then extra angles (p_XXXX_b.jpg, _c, ...), sorted."""
    main = images_dir / product.image_file
    stem, ext = Path(product.image_file).stem, Path(product.image_file).suffix
    angles = sorted(p for p in images_dir.glob(f"{stem}_*{ext}")
                    if re.fullmatch(rf"{re.escape(stem)}_[a-z]{re.escape(ext)}", p.name, re.I))
    return ([main] if main.is_file() else []) + angles


def product_text(product: Product) -> str:
    return f"{product.name}, {product.category.replace('_', ' ')}"


def fingerprint(files: list[Path], text: str) -> str:
    h = hashlib.sha1(text.encode("utf-8"))
    for f in files:
        h.update(f"{f.name}:{f.stat().st_size}".encode())
    return h.hexdigest()[:16]


@dataclass
class BuildReport:
    embedded: int = 0
    reused: int = 0
    no_image: list[str] = field(default_factory=list)       # product ids left out
    bad_images: list[str] = field(default_factory=list)     # file names that could not be read
    seconds: float = 0.0

    no_tone: int = 0

    def summary(self) -> str:
        return (f"embedded {self.embedded}, reused {self.reused}, no image {len(self.no_image)}, "
                f"unreadable images {len(self.bad_images)}, no tone {self.no_tone}, {self.seconds:.0f}s")


def _embed_images(embedder: Embedder, files: list[Path], report: BuildReport,
                  progress=None) -> list[list[float] | None]:
    """Batches; if a batch fails, one by one, so one bad file does not stop the run."""
    out: list[list[float] | None] = []
    for start in range(0, len(files), BATCH):
        if progress:
            progress("images", start, len(files))
        chunk = files[start:start + BATCH]
        try:
            out += embedder.embed_images([f.read_bytes() for f in chunk])
        except Exception:
            for f in chunk:
                try:
                    out += embedder.embed_images([f.read_bytes()])
                except Exception as e:
                    log.warning("unreadable image %s: %s", f.name, type(e).__name__)
                    report.bad_images.append(f.name)
                    out.append(None)
    return out


def build(catalog: Catalog, embedder: Embedder, *, images_dir: Path = IMAGES_DIR,
          previous: CatalogEmbeddings | None = None, progress=None) -> tuple[CatalogEmbeddings, BuildReport]:
    t0 = time.time()
    report = BuildReport()
    if previous is not None and previous.model_id != embedder.model_id:
        previous = None  # other model: nothing is comparable, embed everything again

    keep: dict[str, tuple[list[float], list[float], int, str]] = {}
    tones: dict[str, Tone | None] = {}
    todo: list[tuple[Product, list[Path], str]] = []
    for p in sorted(catalog, key=lambda p: p.product_id):
        files = product_images(p, images_dir)
        if not files:
            report.no_image.append(p.product_id)
            continue
        fp = fingerprint(files, product_text(p))
        try:
            tones[p.product_id] = image_tone(files[0].read_bytes())
        except Exception:
            tones[p.product_id] = None
        if previous is not None and previous.fingerprint(p.product_id) == fp:
            keep[p.product_id] = (previous.image_vector(p.product_id), previous.text_vector(p.product_id),
                                  len(files), fp)
            report.reused += 1
        else:
            todo.append((p, files, fp))

    flat = [f for _, files, _ in todo for f in files]
    img_vecs = _embed_images(embedder, flat, report, progress) if flat else []
    txt_vecs = []
    for start in range(0, len(todo), BATCH):
        txt_vecs += embedder.embed_texts([product_text(p) for p, _, _ in todo[start:start + BATCH]])
        if progress:
            progress("texts", start, len(todo))

    pos = 0
    for (p, files, fp), tv in zip(todo, txt_vecs):
        vecs = [v for v in img_vecs[pos:pos + len(files)] if v is not None]
        pos += len(files)
        if not vecs:
            report.no_image.append(p.product_id)
            continue
        keep[p.product_id] = (mean_vector(vecs), normalise(tv), len(vecs), fp)
        report.embedded += 1

    ids = sorted(keep)
    dims = len(keep[ids[0]][0]) if ids else 512
    emb = CatalogEmbeddings(model_id=embedder.model_id, dims=dims, ids=ids,
                            image=[keep[i][0] for i in ids], text=[keep[i][1] for i in ids],
                            n_images=[keep[i][2] for i in ids], fingerprints=[keep[i][3] for i in ids],
                            tones=[tones.get(i) for i in ids])
    report.no_image.sort()
    report.no_tone = sum(t is None for t in emb.tones)
    report.seconds = time.time() - t0
    return emb, report


def clip_embedder() -> Embedder:
    """Ahmed's ClipEmbedder (same model and image code path as the taste vectors) plus text."""
    from ml.taste.style_dna import ClipEmbedder

    class CatalogClip(ClipEmbedder):
        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            if not texts:
                return []
            self._load()
            import torch

            with torch.no_grad():
                tokens = self._processor(text=texts, return_tensors="pt", padding=True, truncation=True)
                pooled = self._model.text_model(input_ids=tokens["input_ids"],
                                                attention_mask=tokens["attention_mask"]).pooler_output
                feats = self._model.text_projection(pooled)
                feats = feats / feats.norm(dim=-1, keepdim=True)
            return feats.tolist()

    return CatalogClip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="CLIP vectors for every catalog product.")
    ap.add_argument("--catalog", type=Path, default=None, help="catalog CSV (default: GHURFA_CATALOG or products.csv)")
    ap.add_argument("--images", type=Path, default=IMAGES_DIR)
    ap.add_argument("--out", type=Path, default=OUT_BASE, help="output path without extension")
    ap.add_argument("--force", action="store_true", help="re-embed every product")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    catalog = load_catalog_file(args.catalog or catalog_path())
    previous = None if args.force else (load_embeddings(args.out) if args.out.with_suffix(".f16").is_file() else None)
    embedder = clip_embedder()

    def progress(what: str, done: int, total: int) -> None:
        if done % (BATCH * 10) == 0:
            log.info("%s %d/%d", what, done, total)

    log.info("embedding %d products from %s (images in %s)", len(catalog), args.catalog or catalog_path(), args.images)
    emb, report = build(catalog, embedder, images_dir=args.images, previous=previous, progress=progress)
    meta, data = emb.save(args.out)
    log.info("%s", report.summary())
    if report.no_image:
        log.info("no image: %s", ", ".join(report.no_image[:20]) + (" ..." if len(report.no_image) > 20 else ""))
    if report.bad_images:
        log.info("unreadable: %s", ", ".join(report.bad_images[:20]))
    log.info("wrote %s and %s (%d products)", meta.relative_to(REPO_ROOT) if meta.is_relative_to(REPO_ROOT) else meta,
             data.name, len(emb))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
