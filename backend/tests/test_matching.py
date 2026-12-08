"""
test_matching.py

Owner: Shaden (Products)
Purpose: Tests for the catalog loader and matching tools, run on data/rooms/sample_room.json,
the mock products, and small temporary catalogs for edge cases.
"""

import csv
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.schemas.room import Room, StyleDNA
from backend.tools import catalog as catalog_mod
from backend.tools import matching
from backend.tools.catalog import (
    COLUMNS, MOCK_CATALOG, CatalogError, get_catalog, load_catalog_file, use_catalog,
)
from backend.tools.matching import match, room_context, score_set, taste_score, to_item
from backend.tools.registry import ToolInputError, registry
from backend.tools.solver.stylist_api import product_fits, size_limits

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def mock_catalog():
    use_catalog(MOCK_CATALOG)
    yield
    use_catalog(None)


@pytest.fixture
def room() -> Room:
    return Room.model_validate(json.loads(SAMPLE.read_text(encoding="utf-8")))


@pytest.fixture
def majlis(room) -> Room:
    data = room.model_dump(by_alias=True)
    data["room"]["type"] = "majlis"
    data["items"], data["checks"], data["budget"] = [], None, None
    return Room.model_validate(data)


def empty_room(room: Room, width: float, length: float) -> Room:
    """The sample room's taste, but a different size with no openings or items."""
    data = room.model_dump(by_alias=True)
    data["room"].update(width_cm=width, length_cm=length)
    data.update(openings=[], items=[], checks=None, budget=None, renders=[], photos=[])
    return Room.model_validate(data)


def row(pid: str, category: str, w: float, d: float, price: float, **kw) -> dict:
    r = {
        "product_id": pid, "name": f"Test {category} {pid}", "category": category,
        "store": "ABYAT", "width_cm": w, "depth_cm": d, "height_cm": kw.pop("h", 50),
        "price_sar": price, "url": "https://www.abyat.com/", "image_file": f"{pid}.jpg",
        "style_tags": "modern_najdi", "added_by": "Shaden", "verified": "TRUE", "notes": "",
        "room_type": "both", "seats": "", "image_url": "",
    }
    r.update(kw)
    return r


def write_catalog(tmp_path: Path, rows: list[dict], name: str = "products.csv") -> Path:
    path = tmp_path / name
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    use_catalog(path)
    return path


def ids(result) -> list[str]:
    return [c.product_id for c in result.candidates]


# ---------------------------------------------------------------------------
# Catalog loader
# ---------------------------------------------------------------------------


def test_mock_catalog_loads():
    cat = get_catalog()
    assert len(cat) == 10
    p = cat.get("p_0001")
    assert (p.width_cm, p.depth_cm, p.height_cm, p.price_sar) == (168, 212, 105, 3299)
    assert p.style_tags == ("modern_najdi", "warm_modern") and p.verified and p.seats is None
    assert cat.get("p_0004").seats == 3


def test_broken_row_reports_its_line(tmp_path):
    path = write_catalog(tmp_path, [row("p_3001", "rug", 200, 300, 900),
                                    row("p_3002", "rug", -5, 300, 900)])
    with pytest.raises(CatalogError, match=r"line 3 \(p_3002\).*width_cm"):
        load_catalog_file(path)


@pytest.mark.parametrize("bad", [
    {"category": "spaceship"}, {"style_tags": "boho"}, {"room_type": "kitchen"},
    {"verified": "maybe"}, {"price_sar": "free"}, {"product_id": "3001"},
])
def test_invalid_values_are_rejected(tmp_path, bad):
    path = write_catalog(tmp_path, [{**row("p_3001", "rug", 200, 300, 900), **bad}])
    with pytest.raises(CatalogError, match="line 2"):
        load_catalog_file(path)


def test_duplicate_id_and_bad_header(tmp_path):
    path = write_catalog(tmp_path, [row("p_3001", "rug", 200, 300, 900)] * 2)
    with pytest.raises(CatalogError, match="line 3.*duplicate.*line 2"):
        load_catalog_file(path)
    bad = tmp_path / "bad.csv"
    bad.write_text("product_id,name\np_3001,x\n", encoding="utf-8")
    with pytest.raises(CatalogError, match="line 1"):
        load_catalog_file(bad)


def test_env_var_switches_the_catalog(tmp_path, monkeypatch):
    path = write_catalog(tmp_path, [row("p_3001", "rug", 200, 300, 900)])
    use_catalog(None)
    monkeypatch.setenv(catalog_mod.ENV_VAR, str(path))
    assert [p.product_id for p in get_catalog()] == ["p_3001"]


def test_real_catalog_header_is_valid():
    # products.csv may be header only for now, but it must load.
    load_catalog_file(catalog_mod.DEFAULT_CATALOG)


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------


def test_majlis_only_sofa_not_offered_for_a_bedroom(room, majlis):
    res = match(room, "sofa")
    assert "p_0004" not in ids(res) and res.dropped.room_type == 1
    assert "p_0004" in ids(match(majlis, "sofa"))


def test_bedroom_seating_is_offered_in_a_bedroom(room, tmp_path):
    # The rule is the room_type column, not the category: an armchair marked bedroom/both shows up.
    write_catalog(tmp_path, [
        row("p_3030", "sofa", 90, 80, 1899, seats=1, room_type="both"),
        row("p_3031", "sofa", 162, 96, 1899, seats=2, room_type="bedroom"),
        row("p_3032", "sofa", 300, 90, 5000, seats=4, room_type="majlis"),
    ])
    assert ids(match(room, "sofa")) == ["p_3030", "p_3031"]


def test_both_items_are_offered_everywhere(room, majlis):
    for r in (room, majlis):
        assert "p_0005" in ids(match(r, "table"))
        assert "p_0006" in ids(match(r, "rug"))


def test_too_big_products_are_never_returned(room, tmp_path):
    small = empty_room(room, 200, 200)
    write_catalog(tmp_path, [
        row("p_3001", "wardrobe", 120, 58, 1450),
        row("p_3002", "wardrobe", 260, 60, 2600),   # longer than any wall
        row("p_3003", "bed", 180, 210, 3000),       # bed + foot clearance can't fit 200 cm
    ])
    limits = size_limits(small.model_dump(by_alias=True))
    res = match(small, "wardrobe")
    assert ids(res) == ["p_3001"] and res.dropped.fits == 1
    for c in res.candidates:
        assert product_fits(limits, "wardrobe", c.w_cm, c.d_cm)
    bed = match(small, "bed")
    assert bed.candidates == [] and bed.dropped.fits == 1


def test_wall_items_are_never_turned(room, tmp_path, monkeypatch):
    # A wall item that fits only when turned (w and d swapped) is dropped;
    # a free item with the same size may turn, so it is kept.
    limits = {"room_id": room.id, "note": "", "limits": {
        "wardrobe": {"along_wall": True, "options": [[100.0, 200.0]]},
        "table": {"along_wall": False, "options": [[200.0, 100.0]]},
    }}
    monkeypatch.setattr(matching, "size_limits", lambda _room: limits)
    write_catalog(tmp_path, [
        row("p_3001", "wardrobe", 200, 100, 1000),  # fits only if turned
        row("p_3002", "wardrobe", 90, 60, 900),
        row("p_3003", "table", 100, 200, 500),      # free: turning is fine
    ])
    res = match(room, "wardrobe")
    assert ids(res) == ["p_3002"] and res.dropped.fits == 1
    (table,) = match(room, "table").candidates
    assert (table.w_cm, table.d_cm) == (100, 200)  # returned at catalog size, not turned


def test_over_budget_is_dropped(room):
    res = match(room, "bed", max_price_sar=3000)
    assert res.candidates == [] and res.dropped.price == 1
    assert ids(match(room, "bed", max_price_sar=3299)) == ["p_0001"]  # limit is inclusive


def test_min_price_shows_better_pieces(room, tmp_path):
    write_catalog(tmp_path, [row("p_0001", "nightstand", 45, 40, 199),
                             row("p_0002", "nightstand", 45, 40, 899)])
    assert ids(match(room, "nightstand")) == ["p_0001", "p_0002"]  # cheaper first among equals
    res = match(room, "nightstand", min_price_sar=500)
    assert ids(res) == ["p_0002"] and res.dropped.price == 1
    assert ids(match(room, "nightstand", min_price_sar=899)) == ["p_0002"]  # inclusive
    with room_context(room):
        out = registry.call("match_products", {"category": "nightstand", "min_price_sar": 500})
    assert [c.product_id for c in out.candidates] == ["p_0002"]


@pytest.mark.parametrize("w,d,kept", [
    (80, 230, False),    # runner: short side under 140 cm
    (120, 180, False),   # small rug
    (140, 100, False),   # short side 100
    (140, 200, True),    # 2.8 m² of a 16 m² floor
    (200, 290, True),
])
def test_rug_must_suit_the_room(room, tmp_path, w, d, kept):
    write_catalog(tmp_path, [row("p_0001", "rug", w, d, 299, h=1)])
    res = match(room, "rug")
    assert (ids(res) == ["p_0001"]) is kept
    assert res.dropped.fits == (0 if kept else 1)
    assert any("rugs shorter than 140 cm" in n for n in res.notes)


def test_ceiling_lights_are_left_out(room, tmp_path):
    # a pendant's catalog height is its cord: stood on the floor it became a grey slab by the bed
    write_catalog(tmp_path, [
        row("p_3001", "lighting", 106, 10, 299, h=150, name="Fly Pendant 50 Watt - Clear | Gold"),
        row("p_3002", "lighting", 100, 33, 899, h=130, name="Aljanoub 3-Light Glass Chandelier"),
        row("p_3003", "lighting", 46, 46, 499, h=165, name="Miro Oliva Glass Floor Lamp"),
    ])
    res = match(room, "lighting")
    assert ids(res) == ["p_3003"] and res.dropped.fits == 2
    assert any("ceiling lights" in n for n in res.notes)


def test_rug_share_grows_with_the_room(room, tmp_path):
    """160x230 (3.7 m²) suits a 16 m² bedroom but not a 48 m² majlis (under 10%)."""
    write_catalog(tmp_path, [row("p_0001", "rug", 160, 230, 299, h=1)])
    assert ids(match(empty_room(room, 400, 400), "rug")) == ["p_0001"]
    assert ids(match(empty_room(room, 600, 800), "rug")) == []


def test_seats_filter(majlis, tmp_path):
    write_catalog(tmp_path, [
        row("p_3001", "sofa", 200, 90, 3000, seats=3),
        row("p_3002", "sofa", 160, 90, 2000, seats=2),
        row("p_3003", "sofa", 280, 90, 4000, seats=4),
        row("p_3004", "sofa", 220, 90, 2500),  # seats unknown
    ])
    res = match(majlis, "sofa", min_seats=3)
    assert sorted(ids(res)) == ["p_3001", "p_3003"] and res.dropped.seats == 2


def test_exclude_and_unverified(room, tmp_path):
    write_catalog(tmp_path, [
        row("p_3001", "rug", 200, 300, 900),
        row("p_3002", "rug", 200, 300, 800),
        row("p_3003", "rug", 160, 230, 500, verified="FALSE"),
    ])
    res = match(room, "rug", exclude_ids=["p_3002"])
    assert ids(res) == ["p_3001"]
    assert (res.dropped.excluded, res.dropped.unverified) == (1, 1)
    assert "p_3003" in ids(match(room, "rug", include_unverified=True))


def test_dropped_counts_explain_everything(room):
    for cat in ("bed", "sofa", "rug", "desk"):
        res = match(room, cat, max_price_sar=1000)
        assert res.passed + sum(res.dropped.model_dump().values()) == res.in_category


def test_prayer_mat_has_no_size_limit(room):
    res = match(room, "prayer_mat")
    assert ids(res) == ["p_0010"] and any("size not checked" in n for n in res.notes)


# ---------------------------------------------------------------------------
# Ranking and scoring
# ---------------------------------------------------------------------------


def test_rank_by_taste_then_price(room, tmp_path):
    # Sample DNA: modern_najdi 0.52, warm_modern 0.32, classic_gulf 0.16
    write_catalog(tmp_path, [
        row("p_3001", "table", 90, 60, 500, style_tags="modern_najdi"),
        row("p_3002", "table", 90, 60, 300, style_tags="modern_najdi"),
        row("p_3003", "table", 90, 60, 100, style_tags="japandi"),
        row("p_3004", "table", 90, 60, 900, style_tags="modern_najdi;warm_modern"),
    ])
    res = match(room, "table")
    # p_3001 and p_3002 score the same: the room's variety nudge, not the price, orders them
    assert ids(res)[0] == "p_3004" and ids(res)[-1] == "p_3003"
    assert set(ids(res)[1:3]) == {"p_3001", "p_3002"}
    assert [c.taste_score for c in res.candidates] == [0.941, 0.8238, 0.8238, 0.0]


def test_taste_score_is_a_cosine_and_clip_is_a_second_score(room):
    # |DNA| = 0.6312: three liked tags are less close than the two biggest alone
    assert taste_score(("modern_najdi", "warm_modern", "classic_gulf"), room.style_dna) == 0.9147
    assert taste_score(("modern_najdi",), None) == 0.0
    assert taste_score((), room.style_dna) == 0.0
    parts = matching.ScoreParts(taste=0.4, clip=0.8)
    assert parts.combine() == pytest.approx(0.6)
    assert matching.ScoreParts(taste=0.4).combine() == 0.4
    # CLIP scores can reorder candidates once they exist.
    res = match(room, "lighting", clip_scores={"p_0007": 1.0})
    assert res.candidates[0].clip_score == 1.0


def test_one_style_taste_prefers_its_own_style_over_more_tags():
    # The old sum gave the two-tag product 1.0 for both tastes, so both got the same products.
    gulf = StyleDNA(styles={"classic_gulf": 0.8, "warm_modern": 0.2})
    mixed = StyleDNA(styles={"classic_gulf": 0.5, "warm_modern": 0.5})
    assert taste_score(("classic_gulf",), gulf) > taste_score(("classic_gulf", "warm_modern"), gulf)
    assert taste_score(("classic_gulf", "warm_modern"), mixed) > taste_score(("classic_gulf",), mixed)
    # a tag the user does not like lowers the score
    assert taste_score(("classic_gulf", "minimal"), gulf) < taste_score(("classic_gulf",), gulf)


def test_variety_is_fixed_per_room_and_differs_between_rooms():
    assert matching.variety("room_a", "p_0001") == matching.variety("room_a", "p_0001")
    assert all(0 <= matching.variety(f"room_{i}", "p_0001") <= matching.VARIETY for i in range(50))
    # close products take turns: across rooms, each of two equal products comes first sometimes
    firsts = {min(("p_0001", "p_0002"), key=lambda p: -matching.variety(f"room_{i}", p)) for i in range(50)}
    assert firsts == {"p_0001", "p_0002"}


def test_variety_reorders_close_products_but_not_far_ones(room, tmp_path):
    write_catalog(tmp_path, [
        row("p_3001", "table", 90, 60, 500, style_tags="modern_najdi"),
        row("p_3002", "table", 90, 60, 500, style_tags="modern_najdi"),
        row("p_3003", "table", 90, 60, 500, style_tags="japandi"),
    ])
    firsts = set()
    for i in range(30):
        res = match(room.model_copy(update={"id": f"room_{i}"}), "table")
        assert ids(res)[-1] == "p_3003"            # 0.82 apart: never moved up by the nudge
        assert res.candidates[0].score == 0.8238   # the shown score stays the real one
        firsts.add(ids(res)[0])
    assert firsts == {"p_3001", "p_3002"}


def test_limit(room, tmp_path):
    write_catalog(tmp_path, [row(f"p_30{i:02d}", "decor", 20, 20, 100 + i) for i in range(1, 9)])
    res = match(room, "decor", limit=3)
    assert len(res.candidates) == 3 and res.passed == 8


def test_score_room_set_on_the_sample_room(room):
    pids = [it.product_id for it in room.items]
    s = score_set(pids, room.style_dna)
    assert s.item_count == 7
    assert s.total_sar == sum(it.price_sar for it in room.items) == 7244
    # scandinavian: two nightstands + wardrobe = 3 of 7 items.
    assert s.main_style == "scandinavian" and s.style_counts["scandinavian"] == 3
    assert s.main_style_share == pytest.approx(3 / 7, abs=1e-4)
    assert s.outliers == ["p_0001", "p_0006", "p_0007", "p_0010"]
    assert 0 <= s.avg_taste_score <= 1


def test_score_room_set_tie_goes_to_the_users_favourite(room):
    # bed (modern_najdi, warm_modern) + nightstand (japandi, scandinavian): all tags once.
    s = score_set(["p_0001", "p_0003"], room.style_dna)
    assert s.main_style == "modern_najdi" and s.outliers == ["p_0003"]


# ---------------------------------------------------------------------------
# Catalog values are never changed
# ---------------------------------------------------------------------------


def test_catalog_values_are_copied_exactly(room):
    cat = get_catalog()
    for category in ("bed", "wardrobe", "rug", "lighting", "prayer_mat"):
        for c in match(room, category).candidates:
            p = cat.get(c.product_id)
            assert (c.w_cm, c.d_cm, c.h_cm, c.price_sar) == (
                p.width_cm, p.depth_cm, p.height_cm, p.price_sar)


def test_to_item_copies_size_and_price():
    item = to_item("p_0002", "Storage priority")
    p = get_catalog().get("p_0002")
    assert (item.category, item.w_cm, item.d_cm, item.h_cm, item.price_sar) == (
        "wardrobe", p.width_cm, p.depth_cm, p.height_cm, p.price_sar)
    assert not item.is_placed and item.reason == "Storage priority"
    with pytest.raises(ValueError):
        to_item("p_0002", "  ")
    with pytest.raises(KeyError):
        to_item("p_9999", "missing")


def test_products_are_frozen():
    p = get_catalog().get("p_0001")
    with pytest.raises(ValidationError):
        p.price_sar = 1


# ---------------------------------------------------------------------------
# LLM tools
# ---------------------------------------------------------------------------


def test_tools_use_the_room_context(room):
    with room_context(room):
        out = registry.call("match_products", {"category": "bed"})
        assert [c.product_id for c in out.candidates] == ["p_0001"]
        info = registry.call("get_product", {"product_id": "p_0006"})
        assert (info.w_cm, info.d_cm, info.price_sar) == (200, 290, 1199)
        s = registry.call("score_room_set", {"product_ids": ["p_0001", "p_0003", "p_0003"]})
        assert s.total_sar == 3299 + 349 * 2
    with pytest.raises(RuntimeError, match="room_context"):
        registry.call("match_products", {"category": "bed"})


@pytest.mark.parametrize("name, args", [
    ("match_products", {"category": "spaceship"}),
    ("match_products", {"category": "bed", "max_price_sar": -5}),
    ("match_products", {"category": "bed", "limit": 500}),
    ("match_products", {"category": "bed", "price_sar": 1}),        # LLM may not send a price
    ("match_products", {"category": "bed", "exclude_ids": ["bed"]}),
    ("get_product", {"product_id": "sofa"}),
    ("get_product", {"product_id": "p_9999"}),                     # well-formed but unknown
    ("get_product", {"product_id": "p_0001", "w_cm": 10}),
    ("score_room_set", {"product_ids": []}),
    ("score_room_set", {"product_ids": ["p_0001", "p_9999"]}),
])
def test_bad_llm_input_is_rejected(room, name, args):
    with room_context(room), pytest.raises(ToolInputError):
        registry.call(name, args)


def test_bad_input_goes_back_to_the_llm_as_text(room):
    pytest.importorskip("langchain_core")
    (lc,) = registry.as_langchain(["get_product"])
    with room_context(room):
        msg = lc.invoke({"product_id": "p_9999"})
    assert isinstance(msg, str) and "unknown" in msg.lower()


# ---------------------------------------------------------------------------
# CLIP: taste vector and colour tone (fake embeddings; the real file is for the real catalog)
# ---------------------------------------------------------------------------

from ml.products.embed_catalog import CatalogEmbeddings  # noqa: E402


def fake_embeddings(vectors: dict, tones: dict | None = None) -> CatalogEmbeddings:
    ids = sorted(vectors)
    tones = tones or {}
    return CatalogEmbeddings(model_id="fake", dims=2, ids=ids, image=[vectors[i] for i in ids],
                             text=[vectors[i] for i in ids], n_images=[1] * len(ids),
                             fingerprints=["x"] * len(ids), tones=[tones.get(i) for i in ids])


@pytest.fixture
def embeddings():
    def use(vectors, tones=None):
        matching.use_embeddings(fake_embeddings(vectors, tones))
    yield use
    matching.use_embeddings()


@pytest.fixture
def taste_vector(monkeypatch):
    def set_(vec):
        monkeypatch.setattr(matching, "_taste_vector", lambda dna: vec)
    return set_


def test_real_embeddings_only_for_the_real_catalog():
    from backend.tools.catalog import DEFAULT_CATALOG

    assert matching.catalog_embeddings() is None          # tests run on the mock catalog
    use_catalog(DEFAULT_CATALOG)
    try:
        emb = matching.catalog_embeddings()
        assert emb is None or "p_2001" in emb             # built file, if present, is the real one
    finally:
        use_catalog(MOCK_CATALOG)


def test_clip_reorders_candidates_with_equal_tags(room, tmp_path, embeddings, taste_vector):
    write_catalog(tmp_path, [row("p_0001", "nightstand", 45, 40, 199),
                             row("p_0002", "nightstand", 45, 40, 299)])
    assert ids(match(room, "nightstand")) == ["p_0001", "p_0002"]        # tie: cheaper first
    embeddings({"p_0001": [1.0, 0.0], "p_0002": [0.6, 0.8]})
    taste_vector([0.6, 0.8])                                             # the user likes p_0002's look
    res = match(room, "nightstand")
    assert ids(res) == ["p_0002", "p_0001"]
    assert [c.clip_score for c in res.candidates] == [1.0, 0.0]          # scaled within the list
    assert res.candidates[0].score == round(0.5 * res.candidates[0].taste_score + 0.5, 4)


def test_no_taste_vector_keeps_tag_ranking(room, tmp_path, embeddings, taste_vector):
    write_catalog(tmp_path, [row("p_0001", "nightstand", 45, 40, 199),
                             row("p_0002", "nightstand", 45, 40, 299)])
    embeddings({"p_0001": [1.0, 0.0], "p_0002": [0.6, 0.8]})
    taste_vector(None)                       # no inspiration images, or the server restarted
    res = match(room, "nightstand")
    assert ids(res) == ["p_0001", "p_0002"] and all(c.clip_score is None for c in res.candidates)


@pytest.mark.parametrize("light, label", [(0.2, "dark"), (0.39, "dark"), (0.4, "medium"),
                                          (0.69, "medium"), (0.7, "light"), (0.95, "light")])
def test_tone_label(light, label):
    assert matching.tone_label((light, 0.1)) == label
    assert matching.tone_label(None) is None


def test_products_carry_their_tone(room, tmp_path, embeddings):
    write_catalog(tmp_path, [row("p_0001", "nightstand", 45, 40, 199)])
    embeddings({"p_0001": [1.0, 0.0]}, {"p_0001": (0.25, 0.1)})
    assert match(room, "nightstand").candidates[0].tone == "dark"


def test_score_set_flags_furniture_that_clashes_with_the_bed(tmp_path, embeddings):
    write_catalog(tmp_path, [row("p_0001", "bed", 160, 200, 2000), row("p_0002", "wardrobe", 120, 58, 900),
                             row("p_0003", "nightstand", 45, 40, 300), row("p_0004", "rug", 200, 300, 500)])
    v = [1.0, 0.0]
    embeddings({p: v for p in ("p_0001", "p_0002", "p_0003", "p_0004")},
               {"p_0001": (0.75, 0.10),    # light bed: the anchor
                "p_0002": (0.70, 0.15),    # light wardrobe: fine
                "p_0003": (0.25, 0.05),    # dark nightstand: clashes
                "p_0004": (0.10, 0.00)})   # dark rug: not furniture, not checked
    s = score_set(["p_0001", "p_0002", "p_0003", "p_0003", "p_0004"], None)
    assert s.tone_anchor == "p_0001" and s.tone_outliers == ["p_0003"]


def test_score_set_without_embeddings_has_no_tone_info(room):
    s = score_set(["p_0001", "p_0002"], room.style_dna)
    assert s.tone_anchor is None and s.tone_outliers == []


@pytest.mark.parametrize("materials, target", [
    (["light oak", "linen"], 0.75), (["linen", "walnut wood"], 0.3), (["dark oak"], 0.3),
    (["oak"], 0.7), (["velvet", "ash wood"], 0.75), (["brass", "linen"], None),
    (["cashmere"], None),            # "ash" inside another word does not count
    (["walnut", "light oak"], 0.3),  # the first (most prominent) wood wins
    ([], None),
])
def test_wood_tone_from_materials(materials, target):
    from backend.schemas.room import StyleDNA

    assert matching.preferred_lightness(StyleDNA(materials=materials)) == target


def test_tone_fit():
    assert matching.tone_fit((0.3, 0.1), 0.3) == 1.0
    assert matching.tone_fit((0.5, 0.1), 0.3) == 0.5
    assert matching.tone_fit((0.9, 0.1), 0.3) == 0.0
    assert matching.tone_fit(None, 0.3) is None and matching.tone_fit((0.3, 0.1), None) is None


def test_liked_wood_tone_ranks_furniture_higher(room, tmp_path, embeddings):
    write_catalog(tmp_path, [row("p_0001", "nightstand", 45, 40, 199),     # cheaper, light
                             row("p_0002", "nightstand", 45, 40, 299),     # dark walnut-like
                             row("p_0003", "rug", 200, 300, 500, h=1),
                             row("p_0004", "rug", 200, 300, 600, h=1)])
    embeddings({p: [1.0, 0.0] for p in ("p_0001", "p_0002", "p_0003", "p_0004")},
               {"p_0001": (0.85, 0.05), "p_0002": (0.28, 0.12), "p_0003": (0.85, 0.0), "p_0004": (0.28, 0.1)})
    walnut = room.model_copy(update={"style_dna": room.style_dna.model_copy(update={"materials": ["walnut", "linen"]})})
    res = match(walnut, "nightstand")
    assert ids(res) == ["p_0002", "p_0001"] and res.candidates[0].tone_score == 0.95  # 0.28 vs 0.3
    oak = room.model_copy(update={"style_dna": room.style_dna.model_copy(update={"materials": ["light oak"]})})
    assert ids(match(oak, "nightstand")) == ["p_0001", "p_0002"]
    rugs = match(walnut, "rug")                                   # rugs are not wood: no tone score
    # (Ahmed, palette warmth) the order of the two rugs now follows the warm palette, not the price
    assert sorted(ids(rugs)) == ["p_0003", "p_0004"] and all(c.tone_score is None for c in rugs.candidates)


def test_score_parts_combine():
    from backend.tools.matching import ScoreParts

    assert ScoreParts(taste=0.8).combine() == 0.8
    assert ScoreParts(taste=0.8, clip=0.4).combine() == 0.6
    assert ScoreParts(taste=0.8, clip=0.4, tone=1.0).combine() == round(0.75 * 0.6 + 0.25, 4)


@pytest.mark.parametrize("users, min_width", [
    ("couple", 140), ("me", 90), ("me,couple", 140), ("couple,kids", 140), (" Couple ", 140),
    ("kids", None), ("guests", None), ("", None), (None, None),
])
def test_bed_min_width_by_users(room, users, min_width):
    r = room.model_copy(update={"intake": room.intake.model_copy(update={"users": users})})
    assert matching.bed_min_width(r) == min_width


def test_single_beds_are_left_out_for_a_couple(room, tmp_path):
    write_catalog(tmp_path, [row("p_0001", "bed", 90, 190, 900, room_type="bedroom"),
                             row("p_0002", "bed", 140, 190, 1500, room_type="bedroom")])
    couple = room.model_copy(update={"intake": room.intake.model_copy(update={"users": "couple"})})
    res = match(couple, "bed")
    assert ids(res) == ["p_0002"] and res.dropped.fits == 1
    assert any("narrower than 140 cm" in n for n in res.notes)
    kids = room.model_copy(update={"intake": room.intake.model_copy(update={"users": "kids"})})
    assert ids(match(kids, "bed")) == ["p_0001", "p_0002"]


def test_bed_width_uses_the_shorter_side(room, tmp_path):
    """Some catalog rows store a bed's length as its width (a 90x190 single saved as 190 x 90)."""
    write_catalog(tmp_path, [row("p_0001", "bed", 190, 90, 900, room_type="bedroom"),
                             row("p_0002", "bed", 200, 160, 1500, room_type="bedroom")])
    assert ids(match(room, "bed")) == ["p_0002"]        # the sample room is for a couple


# ---------------------------------------------------------------------------
# Palette warmth (added by Ahmed): the chosen palette nudges warmer or cooler photos up
# ---------------------------------------------------------------------------


def test_warm_palette_ranks_warmer_photos_higher(room, tmp_path, embeddings):
    write_catalog(tmp_path, [row("p_0003", "rug", 200, 300, 500, h=1),   # cheaper, cool photo
                             row("p_0004", "rug", 200, 300, 600, h=1)])  # warm photo
    embeddings({p: [1.0, 0.0] for p in ("p_0003", "p_0004")},
               {"p_0003": (0.6, -0.1), "p_0004": (0.6, 0.3)})
    warm = room.model_copy(update={"style_dna": room.style_dna.model_copy(update={"warmth": 0.8})})
    res = match(warm, "rug")
    assert ids(res) == ["p_0004", "p_0003"]
    assert [c.palette_score for c in res.candidates] == [1.0, 0.1111]   # on the fixed band
    cool = room.model_copy(update={"style_dna": room.style_dna.model_copy(update={"warmth": 0.2})})
    assert ids(match(cool, "rug")) == ["p_0003", "p_0004"]


def test_neutral_or_missing_palette_gives_no_palette_score(room, tmp_path, embeddings):
    write_catalog(tmp_path, [row("p_0003", "rug", 200, 300, 500, h=1),
                             row("p_0004", "rug", 200, 300, 600, h=1)])
    embeddings({p: [1.0, 0.0] for p in ("p_0003", "p_0004")},
               {"p_0003": (0.6, -0.1), "p_0004": (0.6, 0.3)})
    neutral = room.model_copy(update={"style_dna": room.style_dna.model_copy(update={"warmth": 0.55})})
    no_palette = room.model_copy(update={"style_dna": room.style_dna.model_copy(update={"palette": []})})
    for r in (neutral, no_palette):
        res = match(r, "rug")
        assert ids(res) == ["p_0003", "p_0004"]                   # back to price order
        assert all(c.palette_score is None for c in res.candidates)


def test_score_parts_combine_with_palette():
    from backend.tools.matching import ScoreParts

    assert ScoreParts(taste=0.8, palette=1.0).combine() == round(0.85 * 0.8 + 0.15, 4)
    assert ScoreParts(taste=0.8, palette=None).combine() == 0.8


# --- test mode (GHURFA_NO_SPEND=1): products with a real 3D model first and alone ---

def test_test_mode_keeps_only_products_with_a_3d_model(room, monkeypatch, tmp_path):
    from ml.vision import product_to_3d as p3d
    rows = list(csv.DictReader(open(MOCK_CATALOG, encoding="utf-8")))
    stand = next(r for r in rows if r["category"] == "nightstand")
    rows.append(dict(stand, product_id="p_0099"))               # a second nightstand, same size
    path = tmp_path / "two_stands.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    use_catalog(path)
    assert set(ids(match(room, "nightstand", limit=50))) == {stand["product_id"], "p_0099"}
    monkeypatch.setenv("GHURFA_NO_SPEND", "1")
    monkeypatch.setattr(p3d, "modelled_ids", lambda: {"p_0099"})
    assert ids(match(room, "nightstand", limit=50)) == ["p_0099"]


def test_test_mode_changes_nothing_when_no_product_has_a_model(room, monkeypatch):
    from ml.vision import product_to_3d as p3d
    before = ids(match(room, "nightstand", limit=50))
    monkeypatch.setenv("GHURFA_NO_SPEND", "1")
    monkeypatch.setattr(p3d, "modelled_ids", lambda: set())
    assert ids(match(room, "nightstand", limit=50)) == before


def test_no_trellis_mode_also_prefers_ready_models(room, monkeypatch):
    from ml.vision import product_to_3d as p3d
    monkeypatch.setenv("GHURFA_NO_TRELLIS", "1")
    assert p3d.no_trellis() and not p3d.no_spend()


def _two_stands(tmp_path, price_b=None):
    rows = list(csv.DictReader(open(MOCK_CATALOG, encoding="utf-8")))
    stand = next(r for r in rows if r["category"] == "nightstand")
    rows.append(dict(stand, product_id="p_0099", price_sar=price_b or stand["price_sar"]))
    path = tmp_path / "two_stands.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    use_catalog(path)
    return stand["product_id"]


def test_a_product_with_a_3d_model_gets_a_small_head_start(room, monkeypatch, tmp_path):
    from ml.vision import product_to_3d as p3d
    first = _two_stands(tmp_path)
    monkeypatch.setattr(p3d, "ready_only", lambda: False)
    monkeypatch.setattr(p3d, "modelled_ids", lambda: {"p_0099"})
    res = match(room, "nightstand", limit=50)
    assert ids(res) == ["p_0099", first]                         # same product otherwise: the ready one first
    assert res.candidates[0].score - res.candidates[1].score == pytest.approx(matching.READY_BONUS, abs=1e-3)


def test_after_the_3d_limit_only_ready_products(room, monkeypatch, tmp_path):
    from ml.vision import product_to_3d as p3d
    _two_stands(tmp_path)
    monkeypatch.setattr(p3d, "trellis_used", lambda: 100)
    monkeypatch.setenv("GHURFA_TRELLIS_LIMIT", "100")
    monkeypatch.setattr(p3d, "modelled_ids", lambda: {"p_0099"})
    assert ids(match(room, "nightstand", limit=50)) == ["p_0099"]


def test_table_lamps_are_for_bedrooms_only(room):
    from backend.tools.matching import is_table_lamp
    majlis = room.model_copy(update={"room": room.room.model_copy(update={"type": "majlis"})})
    for c in match(majlis, "lighting").candidates:
        assert not is_table_lamp(get_catalog().get(c.product_id))


def test_a_big_majlis_aims_at_more_seating(room):
    from backend.tools.selection import room_plan
    def sofas(w, l):
        r = room.model_copy(update={"room": room.room.model_copy(update={"type": "majlis", "width_cm": w, "length_cm": l})})
        return next(n.target_qty for n in room_plan(r).needs if n.category == "sofa")
    assert (sofas(350, 400), sofas(450, 400), sofas(600, 500)) == (1, 2, 3)
