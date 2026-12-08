"""
matching.py

Owner: Shaden (Products)
Purpose: Product matching: room type, fit (size limits from the Solver), budget, seats,
closeness to the Style DNA, whole-room coherence; ranked shortlist per category.
Reads (Room state): room, style_dna, intake (keep_items, through the Solver)

Two layers:
- Plain functions (`match`, `product_info`, `score_set`, `to_item`) take a Room and are
  what the nodes and tests call.
- LLM tools (`match_products`, `get_product`, `score_room_set`) wrap them. The LLM only
  sends filters (category, max price, ids); the Room comes from `room_context(room)`,
  which the Stylist node sets before running the agent. Sizes and prices in every
  output are copied from the catalog, never from the LLM.

Scoring: `ScoreParts(taste, clip)`. Taste is how close the product's style tags are to the
Style DNA weights (cosine, see `taste_score`). When CLIP similarity exists (ml/products/embed_catalog.py),
pass it as `clip_scores` and `combine()` mixes both. Then the wood tone (Style DNA materials)
and the palette warmth (Style DNA warmth, added by Ahmed) each nudge the score.
Order: score plus a small variety nudge that is fixed for each room (`variety`), so close
products take turns between rooms instead of the same few winning every design. Ties go to
the cheaper product.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Mapping

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.room import PRODUCT_ID_PATTERN, Category, Item, Room, StyleDNA
from backend.tools.catalog import Catalog, Product, get_catalog
from backend.tools.registry import ToolInputError, tool
from backend.tools.solver.stylist_api import product_fits, size_limits

CLIP_WEIGHT = 0.5  # share of the final score from CLIP, once CLIP scores are passed in

# Colour tone (ml/products/embed_catalog.py): wood/furniture pieces should share a tone.
TONE_CATEGORIES = {"bed", "wardrobe", "nightstand", "desk", "tv_unit", "table"}
TONE_GAP = 0.3     # tone distance (lightness + warmth) above which a piece clashes with the anchor
TONE_WEIGHT = 0.25  # share of the score from matching the wood tone the user's materials name
TONE_SPREAD = 0.4   # lightness difference at which that tone match drops to 0
# Palette warmth (Ahmed): the warmth of the palette the user chose (Style DNA, 0 cool..1 warm)
# nudges warmer or cooler product photos up. Photo warmth (embed_catalog, -1..1) is on another
# scale than palette warmth, so it is placed on a fixed band taken from the real catalog
# (min -0.23, median 0.04, max 0.43): small photo differences stay small score differences.
PALETTE_WEIGHT = 0.15  # share of the score from the palette warmth
PALETTE_NEUTRAL = 0.1  # palette warmth within 0.5 +/- this: no preference, no palette score
PHOTO_COOL, PHOTO_WARM = -0.15, 0.30  # photo warmth that counts as fully cool / fully warm

# Wood tone named in Style DNA materials (Taste reads them from inspiration images, most
# prominent first). Longer phrases first, so "dark oak" is not read as "oak".
WOOD_TONES: list[tuple[str, float]] = [
    ("dark oak", 0.3), ("smoked oak", 0.3), ("dark wood", 0.3), ("white oak", 0.75),
    ("light oak", 0.75), ("light wood", 0.75), ("natural wood", 0.55),
    ("walnut", 0.3), ("espresso", 0.25), ("mahogany", 0.3), ("wenge", 0.25), ("ebony", 0.2),
    ("rosewood", 0.3), ("cherry", 0.4), ("teak", 0.45), ("acacia", 0.5),
    ("oak", 0.7), ("ash", 0.75), ("birch", 0.78), ("beech", 0.72), ("pine", 0.75), ("maple", 0.75),
    ("rattan", 0.7), ("bamboo", 0.72), ("whitewash", 0.85), ("bleached", 0.82),
]
_UNSET = object()
_embeddings_override = _UNSET


def use_embeddings(emb=_UNSET) -> None:
    """Tests: force a CatalogEmbeddings (or None for none); no argument goes back to auto."""
    global _embeddings_override
    _embeddings_override = emb


def catalog_embeddings():
    """CLIP vectors and tones for the real catalog (data/catalog/clip_embeddings.*), or None.
    Only for the catalog they were built from: mock or test catalogs reuse ids like p_3001."""
    if _embeddings_override is not _UNSET:
        return _embeddings_override
    from backend.tools.catalog import DEFAULT_CATALOG, catalog_path

    if catalog_path().resolve() != DEFAULT_CATALOG.resolve():
        return None
    from ml.products.embed_catalog import load_embeddings

    return load_embeddings()


def preferred_lightness(dna: StyleDNA | None) -> float | None:
    """Target wood lightness from the first Style DNA material that names a wood tone."""
    if dna is None:
        return None
    for material in dna.materials:
        m = material.lower()
        for phrase, light in WOOD_TONES:
            if re.search(rf"(?<![a-z]){re.escape(phrase)}(?![a-z])", m):
                return light
    return None


def tone_fit(tone: tuple[float, float] | None, target: float | None) -> float | None:
    """1 when the piece's lightness is the target, 0 at TONE_SPREAD away or more."""
    if tone is None or target is None:
        return None
    return round(max(0.0, 1 - abs(tone[0] - target) / TONE_SPREAD), 4)


def tone_label(tone: tuple[float, float] | None) -> str | None:
    if tone is None:
        return None
    light = tone[0]
    return "light" if light >= 0.7 else "dark" if light < 0.4 else "medium"


def tone_distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def _taste_vector(dna: StyleDNA | None) -> list[float] | None:
    """The user's CLIP taste vector (mean of their inspiration images), if Taste has one."""
    if dna is None or not dna.embedding_id:
        return None
    from backend.tools.taste import get_taste_embedding

    return get_taste_embedding(dna.embedding_id)


def clip_taste_scores(dna: StyleDNA | None, product_ids: list[str]) -> dict[str, float]:
    """0..1 per product: how close its photos are to the user's inspiration images, scaled
    within these products (CLIP rates same-category photos alike; the order is what counts)."""
    emb = catalog_embeddings()
    vec = _taste_vector(dna)
    if emb is None or vec is None:
        return {}
    sims = {pid: sum(x * y for x, y in zip(vec, emb.image_vector(pid)))
            for pid in product_ids if pid in emb}
    if not sims:
        return {}
    lo, hi = min(sims.values()), max(sims.values())
    return {pid: round((v - lo) / (hi - lo), 4) if hi > lo else 1.0 for pid, v in sims.items()}

def palette_scores(dna: StyleDNA | None, product_ids: list[str]) -> dict[str, float]:
    """0..1 per product: how well its photo's warmth follows the user's palette. With a warm
    palette a warm photo scores near 1 and a cool one near 0; a cool palette the other way round.
    Empty when there is no palette, the palette is neutral, or there are no product tones."""
    if dna is None or not dna.palette or abs(dna.warmth - 0.5) < PALETTE_NEUTRAL:
        return {}
    emb = catalog_embeddings()
    if emb is None:
        return {}
    wants_warm = dna.warmth > 0.5
    out: dict[str, float] = {}
    for pid in product_ids:
        tone = emb.tone(pid) if pid in emb else None
        if tone is None:
            continue
        warm = min(1.0, max(0.0, (tone[1] - PHOTO_COOL) / (PHOTO_WARM - PHOTO_COOL)))
        out[pid] = round(warm if wants_warm else 1 - warm, 4)
    return out

# Filters in the order they run. Each dropped product is counted under the first one it fails.
FILTERS = ("room_type", "fits", "price", "seats", "excluded", "unverified")

# A rug must suit the room, not just fit in it: no runners or mats in place of a room rug.
RUG_MIN_SIDE_CM = 140      # shorter side
RUG_MIN_FLOOR_SHARE = 0.10  # of the room's floor area


# Bed width for who sleeps there (intake.users: "me", "couple", "kids", "guests", comma-joined).
BED_MIN_WIDTH_CM = {"couple": 140, "me": 90}


def bed_min_width(room: Room) -> float | None:
    """Narrowest bed for this room's users: a couple needs a double, one adult a single."""
    users = {u.strip() for u in ((room.intake.users if room.intake else None) or "").lower().split(",")}
    widths = [BED_MIN_WIDTH_CM[u] for u in users if u in BED_MIN_WIDTH_CM]
    return max(widths) if widths else None


# Ceiling lights hang from the ceiling, but the Solver, the 3D and the render stand every piece on the
# floor, and their catalog height is the cord: a pendant became a 150 cm grey slab next to the bed.
# Left out until hanging pieces are supported.
CEILING_LIGHT_WORDS = ("pendant", "chandelier", "ceiling", "ثريا", "معلق")


def is_ceiling_light(p: Product) -> bool:
    name = p.name.lower()
    return p.category == "lighting" and any(w in name for w in CEILING_LIGHT_WORDS)


<<<<<<< HEAD
# A table lamp belongs on a nightstand (or a desk): outside a bedroom it ended up on the coffee table.
# Other rooms get floor lamps only. As tall as this or lower counts as a table lamp (as in the solver).
TABLE_LAMP_MAX_H_CM = 100.0


def is_table_lamp(p: Product) -> bool:
    return p.category == "lighting" and p.height_cm <= TABLE_LAMP_MAX_H_CM


=======
>>>>>>> ceca8fb7d1ae5f4b12afbe81a3d25c09dacebc8e
def rug_too_small(room: Room, width_cm: float, depth_cm: float) -> bool:
    floor = room.room.width_cm * room.room.length_cm
    return min(width_cm, depth_cm) < RUG_MIN_SIDE_CM or width_cm * depth_cm < RUG_MIN_FLOOR_SHARE * floor


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


class ScoreParts(BaseModel):
    taste: float = Field(ge=0, le=1)                  # Style DNA tags
    clip: float | None = Field(default=None, ge=0, le=1)  # photos vs the user's inspiration
    tone: float | None = Field(default=None, ge=0, le=1)  # wood tone vs the materials they like
    palette: float | None = Field(default=None, ge=0, le=1)  # photo warmth vs the palette chosen

    def combine(self, clip_weight: float = CLIP_WEIGHT, tone_weight: float = TONE_WEIGHT,
                palette_weight: float = PALETTE_WEIGHT) -> float:
        score = self.taste if self.clip is None else (1 - clip_weight) * self.taste + clip_weight * self.clip
        if self.tone is not None:
            score = (1 - tone_weight) * score + tone_weight * self.tone
        if self.palette is not None:
            score = (1 - palette_weight) * score + palette_weight * self.palette
        return round(score, 4)


def taste_score(style_tags: tuple[str, ...] | list[str], dna: StyleDNA | None) -> float:
    """Cosine between the product's tags (each counts the same) and the Style DNA weights, 0..1.
    No DNA or no tags: 0.

    Not a plain sum: a sum gave a product with two liked tags the full score for many different
    tastes, so the same few products won every design. With the cosine a product that has only the
    user's main style is not beaten just because another has more tags, and a tag the user does not
    like lowers the score."""
    if dna is None or not dna.styles or not style_tags:
        return 0.0
    tags = set(style_tags)
    norm = sum(w * w for w in dna.styles.values()) ** 0.5
    if norm == 0:
        return 0.0
    return round(min(1.0, sum(dna.styles.get(t, 0.0) for t in tags) / (len(tags) ** 0.5 * norm)), 4)


VARIETY = 0.06   # largest variety nudge (scores run 0 to 1); a bit more than READY_BONUS


def variety(room_id: str, product_id: str) -> float:
    """0..VARIETY, fixed for this room and product: products within a few points of each other take
    turns between rooms, while one room keeps the same order on every run and every swap. Used only
    to order; the score shown stays the real one."""
    h = hashlib.sha256(f"{room_id}:{product_id}".encode()).digest()
    return VARIETY * int.from_bytes(h[:4], "big") / 0xFFFFFFFF


# ---------------------------------------------------------------------------
# Output shapes (shared by functions and tools)
# ---------------------------------------------------------------------------


class ProductInfo(BaseModel):
    """Catalog facts of one product, as the LLM may quote them."""

    product_id: str
    name: str
    category: Category
    store: str
    w_cm: float
    d_cm: float
    h_cm: float
    price_sar: float
    style_tags: list[str]
    room_type: str
    seats: int | None
    verified: bool
    url: str
    image_file: str
    tone: str | None = None   # light / medium / dark, from the product photo (None: unknown)

    @classmethod
    def of(cls, p: Product) -> ProductInfo:
        emb = catalog_embeddings()
        return cls(
            product_id=p.product_id, name=p.name, category=p.category, store=p.store,
            w_cm=p.width_cm, d_cm=p.depth_cm, h_cm=p.height_cm, price_sar=p.price_sar,
            style_tags=list(p.style_tags), room_type=p.room_type, seats=p.seats,
            verified=p.verified, url=p.url, image_file=p.image_file,
            tone=tone_label(emb.tone(p.product_id)) if emb is not None else None,
        )


class Candidate(ProductInfo):
    taste_score: float
    clip_score: float | None = None
    tone_score: float | None = None   # how close its wood tone is to the one the user likes
    palette_score: float | None = None  # how well its warmth follows the chosen palette
    score: float


READY_BONUS = 0.05   # head start for a product that already has a 3D model (scores run 0 to 1)


class Dropped(BaseModel):
    room_type: int = 0
    fits: int = 0
    price: int = 0
    seats: int = 0
    excluded: int = 0
    unverified: int = 0


class MatchResult(BaseModel):
    category: Category
    candidates: list[Candidate]
    in_category: int   # catalog products of this category before filtering
    passed: int        # products left after all filters (candidates is the top `limit`)
    dropped: Dropped
    notes: list[str] = Field(default_factory=list)


class RoomSetScore(BaseModel):
    item_count: int
    main_style: str | None
    main_style_share: float = Field(ge=0, le=1)   # share of items carrying main_style
    style_counts: dict[str, int]
    outliers: list[str]                           # product ids without main_style
    avg_taste_score: float = Field(ge=0, le=1)
    total_sar: float = Field(ge=0)
    tone_anchor: str | None = None                # the piece the others' tone is compared with
    tone_outliers: list[str] = Field(default_factory=list)  # furniture whose tone clashes with it


# ---------------------------------------------------------------------------
# Plain functions
# ---------------------------------------------------------------------------


def match(
    room: Room,
    category: str,
    *,
    max_price_sar: float | None = None,
    min_price_sar: float | None = None,
    min_seats: int | None = None,
    exclude_ids: tuple[str, ...] | list[str] = (),
    include_unverified: bool = False,
    limit: int = 5,
    clip_scores: Mapping[str, float] | None = None,
    catalog: Catalog | None = None,
) -> MatchResult:
    """Ranked shortlist for one category. See FILTERS for the filter order."""
    catalog = catalog or get_catalog()
    pool = catalog.by_category(category)
    dropped = Counter()
    notes: list[str] = []

    limits = size_limits(room.model_dump(by_alias=True))
    has_limit = category in limits["limits"]
    if not has_limit:
        notes.append(f"no size limit for {category}: size not checked")
    elif not limits["limits"][category]["options"]:
        notes.append(f"no free space left for any {category}")

    min_bed = bed_min_width(room) if category == "bed" else None
    if min_bed:
        notes.append(f"beds narrower than {min_bed:g} cm are left out for these users (counted as fits)")
    if category == "rug":
        notes.append(f"rugs shorter than {RUG_MIN_SIDE_CM} cm on a side or under "
                     f"{RUG_MIN_FLOOR_SHARE:.0%} of the floor are left out (counted as fits)")
    if category == "lighting":
        notes.append("ceiling lights (pendants, chandeliers) are left out: only floor and table lamps "
                     "(counted as fits)")
<<<<<<< HEAD
        if room.room.type != "bedroom":
            notes.append(f"table lamps (up to {TABLE_LAMP_MAX_H_CM:g} cm) are for bedrooms: only floor lamps "
                         "here (counted as fits)")
=======
>>>>>>> ceca8fb7d1ae5f4b12afbe81a3d25c09dacebc8e

    excluded = set(exclude_ids)
    kept: list[Product] = []
    for p in pool:
        if not p.suits_room(room.room.type):
            dropped["room_type"] += 1
        elif has_limit and not product_fits(limits, category, p.width_cm, p.depth_cm):
            dropped["fits"] += 1
        elif category == "rug" and rug_too_small(room, p.width_cm, p.depth_cm):
            dropped["fits"] += 1
        elif is_ceiling_light(p):
            dropped["fits"] += 1
<<<<<<< HEAD
        elif room.room.type != "bedroom" and is_table_lamp(p):    # table lamps: bedrooms only
            dropped["fits"] += 1
=======
>>>>>>> ceca8fb7d1ae5f4b12afbe81a3d25c09dacebc8e
        elif min_bed and min(p.width_cm, p.depth_cm) < min_bed:  # some rows store length as width
            dropped["fits"] += 1
        elif max_price_sar is not None and p.price_sar > max_price_sar:
            dropped["price"] += 1
        elif min_price_sar is not None and p.price_sar < min_price_sar:
            dropped["price"] += 1
        elif min_seats is not None and (p.seats is None or p.seats < min_seats):
            dropped["seats"] += 1
        elif p.product_id in excluded:
            dropped["excluded"] += 1
        elif not p.verified and not include_unverified:
            dropped["unverified"] += 1
        else:
            kept.append(p)

    # 3D models (Basma). Test modes (GHURFA_NO_TRELLIS / GHURFA_NO_SPEND), or the TRELLIS limit reached:
    # only products that already have a 3D model, when one of them passes every filter above. Otherwise
    # they get a small head start (READY_BONUS) in the ranking: chosen when they suit the taste about as
    # well, never forced, so designs do not all end up with the same few products.
    from ml.vision.product_to_3d import modelled_ids, ready_only   # here: matching stays light to import
    ready = modelled_ids()
    if ready_only() and any(p.product_id in ready for p in kept):
        kept = [p for p in kept if p.product_id in ready]
        notes.append("only products that already have a 3D model (test mode or 3D model limit reached)")

    if clip_scores is None:
        clip_scores = clip_taste_scores(room.style_dna, [p.product_id for p in kept])
    pal_scores = palette_scores(room.style_dna, [p.product_id for p in kept])
    target = preferred_lightness(room.style_dna) if category in TONE_CATEGORIES else None
    emb = catalog_embeddings() if target is not None else None
    ranked: list[Candidate] = []
    for p in kept:
        parts = ScoreParts(taste=taste_score(p.style_tags, room.style_dna),
                           clip=clip_scores.get(p.product_id),
                           tone=tone_fit(emb.tone(p.product_id), target) if emb is not None else None,
                           palette=pal_scores.get(p.product_id))
        bonus = READY_BONUS if p.product_id in ready else 0.0
        ranked.append(Candidate(**ProductInfo.of(p).model_dump(), taste_score=parts.taste,
                                clip_score=parts.clip, tone_score=parts.tone,
                                palette_score=parts.palette, score=round(min(1.0, parts.combine() + bonus), 4)))
    ranked.sort(key=lambda c: (-(c.score + variety(room.id, c.product_id)), c.price_sar, c.product_id))

    if room.style_dna is None or not room.style_dna.styles:
        notes.append("no Style DNA yet: ranked by price only")
    return MatchResult(
        category=category, candidates=ranked[:limit], in_category=len(pool),
        passed=len(ranked), dropped=Dropped(**dropped), notes=notes,
    )


def product_info(product_id: str, catalog: Catalog | None = None) -> ProductInfo:
    return ProductInfo.of((catalog or get_catalog()).get(product_id))


def tone_check(products: list[Product]) -> tuple[str | None, list[str]]:
    """Anchor piece (the bed, else the biggest furniture piece with a known tone) and the
    furniture pieces whose tone is more than TONE_GAP away from it."""
    emb = catalog_embeddings()
    if emb is None:
        return None, []
    pieces = [p for p in products if p.category in TONE_CATEGORIES and emb.tone(p.product_id)]
    if not pieces:
        return None, []
    anchor = min(pieces, key=lambda p: (p.category != "bed", -p.width_cm * p.depth_cm, p.product_id))
    base = emb.tone(anchor.product_id)
    outliers = [p.product_id for p in pieces
                if p.product_id != anchor.product_id and tone_distance(emb.tone(p.product_id), base) > TONE_GAP]
    return anchor.product_id, list(dict.fromkeys(outliers))


def score_set(
    product_ids: list[str], dna: StyleDNA | None, catalog: Catalog | None = None
) -> RoomSetScore:
    """How well a set of products goes together (repeats count, e.g. two nightstands)."""
    catalog = catalog or get_catalog()
    products = [catalog.get(pid) for pid in product_ids]
    if not products:
        return RoomSetScore(item_count=0, main_style=None, main_style_share=0, style_counts={},
                            outliers=[], avg_taste_score=0, total_sar=0)
    counts = Counter(t for p in products for t in p.style_tags)
    weights = dna.styles if dna is not None else {}
    # Most items first; a tie goes to the style the user likes more, then by name.
    main = min(counts, key=lambda t: (-counts[t], -weights.get(t, 0.0), t))
    tastes = [taste_score(p.style_tags, dna) for p in products]
    anchor, tone_outliers = tone_check(products)
    return RoomSetScore(
        item_count=len(products),
        main_style=main,
        main_style_share=round(counts[main] / len(products), 4),
        style_counts=dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        outliers=list(dict.fromkeys(p.product_id for p in products if main not in p.style_tags)),
        avg_taste_score=round(sum(tastes) / len(tastes), 4),
        total_sar=round(sum(p.price_sar for p in products), 2),
        tone_anchor=anchor,
        tone_outliers=tone_outliers,
    )


def to_item(product_id: str, reason: str, catalog: Catalog | None = None) -> Item:
    """A Room item for the Stylist's selection. Size and price come from the catalog;
    the position stays empty until the Solver places it."""
    if not reason or not reason.strip():
        raise ValueError("every selected item needs a reason")
    p = (catalog or get_catalog()).get(product_id)
    return Item(
        product_id=p.product_id, category=p.category,
        w_cm=p.width_cm, d_cm=p.depth_cm, h_cm=p.height_cm, price_sar=p.price_sar,
        reason=reason.strip(),
    )


# ---------------------------------------------------------------------------
# Room context for the LLM tools
# ---------------------------------------------------------------------------

_room: ContextVar[Room | None] = ContextVar("matching_room", default=None)


@contextmanager
def room_context(room: Room) -> Iterator[Room]:
    """Run the Stylist's tools against this room: `with room_context(room): agent.invoke(...)`."""
    token = _room.set(room)
    try:
        yield room
    finally:
        _room.reset(token)


def current_room() -> Room:
    room = _room.get()
    if room is None:
        raise RuntimeError("matching tools need a room: wrap the call in room_context(room)")
    return room


# ---------------------------------------------------------------------------
# LLM tools
# ---------------------------------------------------------------------------

_Strict = ConfigDict(extra="forbid")
ProductIdStr = Field(pattern=PRODUCT_ID_PATTERN)


class MatchProductsIn(BaseModel):
    model_config = _Strict

    category: Category
    max_price_sar: float | None = Field(default=None, gt=0, description="Drop products above this price.")
    min_price_sar: float | None = Field(default=None, gt=0,
                                        description="Drop products below this price, to see better pieces when the budget allows.")
    min_seats: int | None = Field(default=None, ge=1, le=20, description="Seating only: at least this many seats.")
    exclude_ids: list[str] = Field(default_factory=list, max_length=200,
                                   description="Product ids to leave out (already rejected or picked).")
    include_unverified: bool = Field(default=False, description="Also return products not yet checked by the team.")
    limit: int = Field(default=5, ge=1, le=20)


class GetProductIn(BaseModel):
    model_config = _Strict

    product_id: str = ProductIdStr


class ScoreRoomSetIn(BaseModel):
    model_config = _Strict

    product_ids: list[str] = Field(min_length=1, max_length=40)


def _check_ids(ids: list[str]) -> None:
    import re

    bad = [i for i in ids if not re.match(PRODUCT_ID_PATTERN, i)]
    if bad:
        raise ToolInputError(f"not product ids (format p_XXXX): {bad}")


def _known(ids: list[str]) -> None:
    catalog = get_catalog()
    unknown = [i for i in ids if i not in catalog]
    if unknown:
        raise ToolInputError(f"unknown product ids: {unknown}")


@tool(
    name="match_products",
    description=(
        "Ranked shortlist of catalog products for one category in the current room. "
        "Keeps only products for this room type that fit the room, "
        "within min/max price and seats, best match to the user's taste first (ties: cheaper "
        "first, so use min_price_sar to see higher-end pieces). Rugs too small for the room are "
        "left out. "
        "`dropped` says how many each filter removed, to explain an empty list. "
        "Sizes and prices in the result are the catalog's: quote them exactly."
    ),
    input=MatchProductsIn,
    output=MatchResult,
)
def match_products(args: MatchProductsIn) -> MatchResult:
    _check_ids(args.exclude_ids)
    return match(
        current_room(), args.category, max_price_sar=args.max_price_sar,
        min_price_sar=args.min_price_sar, min_seats=args.min_seats,
        exclude_ids=args.exclude_ids, include_unverified=args.include_unverified, limit=args.limit,
    )


@tool(
    name="get_product",
    description="Exact size (cm), price (SAR), style tags and store of one catalog product, by id.",
    input=GetProductIn,
    output=ProductInfo,
)
def get_product(args: GetProductIn) -> ProductInfo:
    _known([args.product_id])
    return product_info(args.product_id)


@tool(
    name="score_room_set",
    description=(
        "How well a set of products goes together in the current room: main style, share of "
        "items carrying it, outliers (ids without it), average taste score and total price in SAR, "
        "and tone_outliers: furniture whose colour tone (light/medium/dark wood or finish, from "
        "the photos) clashes with tone_anchor (usually the bed). "
        "List a product twice if it is used twice."
    ),
    input=ScoreRoomSetIn,
    output=RoomSetScore,
)
def score_room_set(args: ScoreRoomSetIn) -> RoomSetScore:
    _check_ids(args.product_ids)
    _known(args.product_ids)
    return score_set(args.product_ids, current_room().style_dna)
