"""
test_embed_catalog.py

Owner: Shaden (Products)
Purpose: Tests for ml/products/embed_catalog.py with a fake CLIP (no torch, no model download):
which images belong to a product, averaging angles, re-runs that reuse vectors, bad images,
and saving/loading the vectors without numpy.
"""

import csv
import hashlib
import math
from pathlib import Path

import pytest

from backend.tools.catalog import COLUMNS, load_catalog_file
from ml.products import embed_catalog as ec

DIMS = 8


class FakeClip:
    """Deterministic unit vectors from the bytes / text. Counts what it was asked to embed."""

    model_id = "fake-clip"

    def __init__(self, bad: set[bytes] = frozenset()):
        self.images, self.texts, self.bad = 0, 0, bad

    @staticmethod
    def _vec(data: bytes) -> list[float]:
        h = hashlib.sha256(data).digest()
        return ec.normalise([b - 128 for b in h[:DIMS]])

    def embed_images(self, images):
        if any(b in self.bad for b in images):
            raise ValueError("cannot identify image file")
        self.images += len(images)
        return [self._vec(b) for b in images]

    def embed_texts(self, texts):
        self.texts += len(texts)
        return [self._vec(t.encode()) for t in texts]


def row(pid, category="bed", name=None):
    return {"product_id": pid, "name": name or f"Test {category} {pid}", "category": category,
            "store": "ABYAT", "width_cm": 100, "depth_cm": 100, "height_cm": 50, "price_sar": 100,
            "url": "https://www.abyat.com/", "image_file": f"{pid}.jpg", "style_tags": "minimal",
            "added_by": "Shaden", "verified": "TRUE", "notes": "", "room_type": "both",
            "seats": "", "image_url": ""}


@pytest.fixture
def setup(tmp_path):
    images = tmp_path / "images"
    images.mkdir()

    def make(rows, files):
        path = tmp_path / "products.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS)
            w.writeheader()
            w.writerows(rows)
        for name, data in files.items():
            (images / name).write_bytes(data)
        return load_catalog_file(path), images

    return make


def norm(v):
    return math.sqrt(sum(x * x for x in v))


def test_product_images_main_then_angles(setup):
    cat, images = setup([row("p_0001"), row("p_0010")], {
        "p_0001.jpg": b"a", "p_0001_c.jpg": b"c", "p_0001_b.jpg": b"b",
        "p_0001_bb.jpg": b"x",            # not an angle name
        "p_0010.jpg": b"other product",   # p_0010 must not count as an angle of p_0001
    })
    names = [f.name for f in ec.product_images(cat.get("p_0001"), images)]
    assert names == ["p_0001.jpg", "p_0001_b.jpg", "p_0001_c.jpg"]


def test_angles_are_averaged_and_normalised(setup):
    cat, images = setup([row("p_0001")], {"p_0001.jpg": b"a", "p_0001_b.jpg": b"b"})
    emb, rep = ec.build(cat, FakeClip(), images_dir=images)
    expected = ec.mean_vector([FakeClip._vec(b"a"), FakeClip._vec(b"b")])
    assert emb.ids == ["p_0001"] and emb.n_images == [2] and rep.embedded == 1
    assert emb.image_vector("p_0001") == pytest.approx(expected)
    assert norm(emb.image_vector("p_0001")) == pytest.approx(1)
    assert emb.text_vector("p_0001") == pytest.approx(FakeClip._vec(b"Test bed p_0001, bed"))


def test_angle_only_product_still_counts(setup):
    cat, images = setup([row("p_0001")], {"p_0001_b.jpg": b"b"})
    emb, rep = ec.build(cat, FakeClip(), images_dir=images)
    assert emb.ids == ["p_0001"] and rep.no_image == []


def test_product_without_images_is_reported_and_left_out(setup):
    cat, images = setup([row("p_0001"), row("p_0002")], {"p_0001.jpg": b"a"})
    emb, rep = ec.build(cat, FakeClip(), images_dir=images)
    assert emb.ids == ["p_0001"] and rep.no_image == ["p_0002"]
    assert "p_0002" not in emb and emb.image_vector("p_0002") is None


def test_one_bad_image_does_not_stop_the_run(setup):
    cat, images = setup([row("p_0001"), row("p_0002"), row("p_0003")],
                        {"p_0001.jpg": b"a", "p_0002.jpg": b"BAD", "p_0002_b.jpg": b"ok",
                         "p_0003.jpg": b"BAD"})
    emb, rep = ec.build(cat, FakeClip(bad={b"BAD"}), images_dir=images)
    assert emb.ids == ["p_0001", "p_0002"]                 # p_0002 keeps its good angle
    assert emb.n_images == [1, 1]
    assert sorted(rep.bad_images) == ["p_0002.jpg", "p_0003.jpg"] and rep.no_image == ["p_0003"]


def test_rerun_reuses_unchanged_products(setup):
    cat, images = setup([row("p_0001"), row("p_0002")], {"p_0001.jpg": b"a", "p_0002.jpg": b"b"})
    first, _ = ec.build(cat, FakeClip(), images_dir=images)

    clip = FakeClip()
    again, rep = ec.build(cat, clip, images_dir=images, previous=first)
    assert (rep.reused, rep.embedded, clip.images, clip.texts) == (2, 0, 0, 0)
    assert again.image == first.image

    (images / "p_0002_b.jpg").write_bytes(b"new angle")     # p_0002 changed
    cat2, _ = setup([row("p_0001"), row("p_0002"), row("p_0003")], {"p_0003.jpg": b"c"})
    clip = FakeClip()
    third, rep = ec.build(cat2, clip, images_dir=images, previous=first)
    assert (rep.reused, rep.embedded) == (1, 2) and clip.images == 3   # p_0002 (2 images) + p_0003
    assert third.ids == ["p_0001", "p_0002", "p_0003"]


def test_renamed_product_is_embedded_again(setup):
    cat, images = setup([row("p_0001", name="Oak bed")], {"p_0001.jpg": b"a"})
    first, _ = ec.build(cat, FakeClip(), images_dir=images)
    cat2, _ = setup([row("p_0001", name="Walnut bed")], {})
    _, rep = ec.build(cat2, FakeClip(), images_dir=images, previous=first)
    assert rep.embedded == 1 and rep.reused == 0


def test_other_model_means_no_reuse(setup):
    cat, images = setup([row("p_0001")], {"p_0001.jpg": b"a"})
    first, _ = ec.build(cat, FakeClip(), images_dir=images)
    other = FakeClip()
    other.model_id = "another-model"
    emb, rep = ec.build(cat, other, images_dir=images, previous=first)
    assert rep.reused == 0 and emb.model_id == "another-model"


def test_save_and_load_round_trip_without_numpy(setup, tmp_path):
    cat, images = setup([row("p_0001"), row("p_0002")], {"p_0001.jpg": b"a", "p_0002.jpg": b"b"})
    emb, _ = ec.build(cat, FakeClip(), images_dir=images)
    base = tmp_path / "out" / "clip_embeddings"
    base.parent.mkdir()
    meta, data = emb.save(base)
    assert data.stat().st_size == 2 * 2 * DIMS * 2          # 2 products, image + text, float16
    back = ec.CatalogEmbeddings.load(base)
    assert back.ids == emb.ids and back.model_id == "fake-clip" and back.n_images == [1, 1]
    for pid in emb.ids:  # float16 keeps about 3 decimals
        assert back.image_vector(pid) == pytest.approx(emb.image_vector(pid), abs=1e-3)
        assert back.text_vector(pid) == pytest.approx(emb.text_vector(pid), abs=1e-3)
    assert ec.load_embeddings(base).ids == emb.ids
    assert ec.load_embeddings(tmp_path / "missing" / "clip_embeddings") is None


def test_corrupt_saved_file_is_refused(setup, tmp_path):
    cat, images = setup([row("p_0001")], {"p_0001.jpg": b"a"})
    emb, _ = ec.build(cat, FakeClip(), images_dir=images)
    base = tmp_path / "clip_embeddings"
    _, data = emb.save(base)
    data.write_bytes(data.read_bytes()[:-2])
    with pytest.raises(ValueError, match="does not match"):
        ec.CatalogEmbeddings.load(base)


def test_main_writes_both_files(setup, tmp_path, monkeypatch):
    cat, images = setup([row("p_0001")], {"p_0001.jpg": b"a"})
    monkeypatch.setattr(ec, "clip_embedder", lambda: FakeClip())
    base = tmp_path / "clip_embeddings"
    assert ec.main(["--catalog", str(tmp_path / "products.csv"), "--images", str(images),
                    "--out", str(base)]) == 0
    assert base.with_suffix(".json").is_file() and base.with_suffix(".f16").is_file()
    assert ec.CatalogEmbeddings.load(base).ids == ["p_0001"]
