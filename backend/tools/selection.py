"""
selection.py

Owner: Shaden (Products)
Purpose: Deterministic parts of the Stylist: what a room needs, the guardrail check on a
selection (used on every LLM submission), the code-only fallback picker, the answer to a
Solver "doesn't fit" request, and the taste-conflict check.
Reads (Room state): room, intake, style_dna, items (owned ones)

Nothing here calls an LLM. The Stylist agent (backend/nodes/stylist.py) proposes picks;
`check_selection` decides whether they may be written.
"""

from __future__ import annotations

import re
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.room import PRODUCT_ID_PATTERN, Category, Item, Room, StyleDNA
from backend.tools.catalog import Catalog, Product, get_catalog
from backend.tools.matching import (
    TONE_GAP, bed_min_width, catalog_embeddings, current_room, is_ceiling_light, match, rug_too_small, score_set,
    taste_score, to_item, tone_check, tone_distance,
)
from backend.tools.registry import ToolInputError, tool
from backend.tools.solver.stylist_api import product_fits, size_limits, try_product

REASON_MAX = 160
MAX_FIT_CHECKS = 3  # try_product re-solves the room (seconds each)

LARGE_ROOM_CM2 = 200_000  # 20 m²: below this a bedroom gets one wardrobe at most
MAJLIS_MORE_SEATS_M2 = (16.0, 25.0)   # a majlis this big aims at 2, then 3 sofas (seating around the room)
STUDY_WORDS = {"study", "work", "desk", "office"}
TV_WORDS = {"tv", "television"}
STORAGE_WORDS = {"storage", "closet", "clothes", "organised", "organized"}

# Fallback picker: how much of the budget to aim for, and how to share it between categories.
TARGET_SPEND = 0.75     # of the budget for items to buy (the LLM prompt says 60-90%)
TASTE_TIER = 0.02       # candidates this close to the best taste score count as equally good
SPEND_WEIGHT = {
    "bed": 30, "wardrobe": 22, "sofa": 18, "desk": 8, "desk_chair": 5, "tv_unit": 8,
    "table": 8, "rug": 8, "nightstand": 5, "lighting": 3, "decor": 2, "prayer_mat": 1,
}


# ---------------------------------------------------------------------------
# What the room needs
# ---------------------------------------------------------------------------


class Need(BaseModel):
    category: Category
    min_qty: int = Field(ge=0)
    max_qty: int = Field(ge=0)
    target_qty: int = Field(ge=0)   # what the fallback picks
    required: bool = False


class RoomPlan(BaseModel):
    room_type: str
    needs: list[Need]
    budget_sar: float | None          # for items to buy; owned items cost nothing
    min_total_seats: int | None       # majlis: seats for guest_count
    owned: list[str]                  # product ids the user keeps

    def need(self, category: str) -> Need | None:
        return next((n for n in self.needs if n.category == category), None)


def _flags(room: Room) -> set[str]:
    words = set()
    if room.intake:
        for p in room.intake.priorities:
            words.update(re.findall(r"[a-z]+", p.lower()))
    return words


def room_plan(room: Room) -> RoomPlan:
    """Categories and quantities for this room, minus what the user already owns."""
    intake = room.intake
    words = _flags(room)
    # (category, min, max, target, required)
    if room.room.type == "bedroom":
        large = room.room.width_cm * room.room.length_cm >= LARGE_ROOM_CM2
        base = [("bed", 1, 1, 1, True), ("wardrobe", 1, 2 if large else 1, 1, True), ("nightstand", 0, 2, 2, False),
                ("rug", 0, 1, 1, False), ("lighting", 0, 2, 1, False), ("decor", 0, 3, 1, False)]
        if words & STUDY_WORDS:
            base += [("desk", 1, 1, 1, False), ("desk_chair", 1, 1, 1, False)]
    else:
        # a bigger majlis is lined with more seating (one sofa left the room looking empty)
        area_m2 = room.room.width_cm * room.room.length_cm / 10_000
        sofas = 1 + (area_m2 >= MAJLIS_MORE_SEATS_M2[0]) + (area_m2 >= MAJLIS_MORE_SEATS_M2[1])
        base = [("sofa", 1, 4, sofas, True), ("table", 0, 2, 1, False), ("rug", 0, 2, 1, False),
                ("lighting", 0, 2, 1, False), ("decor", 0, 3, 1, False)]
    if words & TV_WORDS:
        base.append(("tv_unit", 0, 1, 1, False))
    if intake and intake.prayer_area:
        base.append(("prayer_mat", 1, 1, 1, False))

    owned_ids = set(intake.keep_items) if intake else set()
    owned_cats = Counter(it.category for it in room.items if it.product_id in owned_ids)
    needs = []
    for cat, lo, hi, target, req in base:
        have = owned_cats.get(cat, 0)
        needs.append(Need(category=cat, min_qty=max(0, lo - have), max_qty=max(0, hi - have),
                          target_qty=max(0, target - have), required=req and have == 0))
    seats = None
    if room.room.type == "majlis" and intake and intake.guest_count:
        owned_seats = 0
        catalog = get_catalog()
        for it in room.items:
            if it.product_id in owned_ids and it.product_id in catalog:
                owned_seats += catalog.get(it.product_id).seats or 0
        seats = max(0, intake.guest_count - owned_seats) or None
    return RoomPlan(
        room_type=room.room.type, needs=needs,
        budget_sar=intake.budget_sar if intake else None,
        min_total_seats=seats, owned=sorted(owned_ids & {it.product_id for it in room.items}),
    )


# ---------------------------------------------------------------------------
# Guardrail: check a selection (every LLM submission goes through this)
# ---------------------------------------------------------------------------


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(pattern=PRODUCT_ID_PATTERN)
    reason: str = Field(min_length=1, max_length=REASON_MAX,
                        description="One line for the user. No number unless it is this product's catalog value.")


class SelectionCheck(BaseModel):
    ok: bool
    problems: list[str]               # must be fixed before the selection is accepted
    warnings: list[str]
    total_sar: float
    limit_sar: float | None
    main_style: str | None
    main_style_share: float
    outliers: list[str]
    tone_outliers: list[str] = Field(default_factory=list)


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def numbers_ok(reason: str, p: Product) -> bool:
    """Any number in a reason must be one of this product's catalog values (or in its name)."""
    allowed = {p.width_cm, p.depth_cm, p.height_cm, p.price_sar}
    allowed.update(float(n) for n in _NUMBER.findall(p.name))
    if p.seats:
        allowed.add(float(p.seats))
    text = re.sub(r"(?<=\d),(?=\d{3})", "", reason)  # 1,899 -> 1899
    return all(float(n) in allowed for n in _NUMBER.findall(text))


def check_selection(room: Room, picks: list[Pick], catalog: Catalog | None = None) -> SelectionCheck:
    catalog = catalog or get_catalog()
    plan = room_plan(room)
    problems: list[str] = []
    warnings: list[str] = []
    limits = size_limits(room.model_dump(by_alias=True))["limits"]

    known: list[Product] = []
    for pk in picks:
        if pk.product_id not in catalog:
            problems.append(f"{pk.product_id}: not in the catalog")
            continue
        p = catalog.get(pk.product_id)
        known.append(p)
        need = plan.need(p.category)
        if need is None:
            problems.append(f"{p.product_id}: a {p.category} is not part of a {room.room.type} plan")
        if not p.verified:
            problems.append(f"{p.product_id}: not verified")
        if not p.suits_room(room.room.type):
            problems.append(f"{p.product_id}: is for a {p.room_type}, not a {room.room.type}")
        if p.category in limits and not product_fits(limits, p.category, p.width_cm, p.depth_cm):
            problems.append(f"{p.product_id}: too big for this room")
        if p.category == "rug" and rug_too_small(room, p.width_cm, p.depth_cm):
            problems.append(f"{p.product_id}: rug too small for this room (a runner or mat)")
        if is_ceiling_light(p):
            problems.append(f"{p.product_id}: a ceiling light; pick a floor or table lamp")
        if p.category == "bed" and (mw := bed_min_width(room)) and min(p.width_cm, p.depth_cm) < mw:
            problems.append(f"{p.product_id}: bed too narrow for {room.intake.users} (needs {mw:g} cm or more)")
        if p.product_id in plan.owned:
            problems.append(f"{p.product_id}: the user already owns it")
        if not numbers_ok(pk.reason, p):
            problems.append(f"{p.product_id}: reason has a number that is not this product's catalog value")
        # Test modes (GHURFA_NO_TRELLIS / GHURFA_NO_SPEND) or the 3D model limit reached (Basma): a product with
        # no 3D model is refused when one of the same kind with a model fits (match() then offers only those),
        # so no new model is paid for.
        from ml.vision.product_to_3d import modelled_ids, ready_only   # here: selection stays light to import
        if ready_only() and p.product_id not in modelled_ids():
            ready = [c.product_id for c in match(room, p.category, limit=5, catalog=catalog).candidates
                     if c.product_id in modelled_ids()]
            if ready:
                problems.append(f"{p.product_id}: test mode, pick a {p.category} that has a 3D model: "
                                + ", ".join(ready))

    counts = Counter(p.category for p in known)
    for need in plan.needs:
        n = counts.get(need.category, 0)
        if n > need.max_qty:
            problems.append(f"too many {need.category}: {n}, at most {need.max_qty}")
        if n < need.min_qty:
            available = match(room, need.category, limit=1, catalog=catalog).passed
            msg = f"missing {need.category}: need at least {need.min_qty}"
            (problems if available else warnings).append(
                msg if available else msg + " but no catalog product fits")

    if plan.min_total_seats:
        seats = sum(p.seats or 0 for p in known if p.category == "sofa")
        if seats < plan.min_total_seats:
            problems.append(f"sofas seat {seats}, need {plan.min_total_seats} for the guests")

    total = round(sum(p.price_sar for p in known), 2)
    if plan.budget_sar is not None and total > plan.budget_sar:
        problems.append(f"total {total:g} SAR is over the budget of {plan.budget_sar:g} SAR")

    s = score_set([p.product_id for p in known], room.style_dna, catalog) if known else None
    if s and s.main_style_share < 0.5:
        warnings.append(f"only {s.main_style_share:.0%} of items carry the main style {s.main_style}")
    if s and s.tone_outliers:  # a warning: the photo-based tone is a hint, not a hard rule
        warnings.append(f"colour tone of {', '.join(s.tone_outliers)} clashes with {s.tone_anchor}")
    return SelectionCheck(
        ok=not problems, problems=problems, warnings=warnings, total_sar=total,
        limit_sar=plan.budget_sar, main_style=s.main_style if s else None,
        main_style_share=s.main_style_share if s else 0.0, outliers=s.outliers if s else [],
        tone_outliers=s.tone_outliers if s else [],
    )


def selection_items(room: Room, picks: list[Pick], catalog: Catalog | None = None) -> list[Item]:
    """The new `items`: owned items as they are (with positions), then picks from the catalog."""
    owned = set(room.intake.keep_items) if room.intake else set()
    kept = [it for it in room.items if it.product_id in owned]
    return kept + [to_item(pk.product_id, pk.reason, catalog) for pk in picks]


# ---------------------------------------------------------------------------
# Fallback picker (no LLM)
# ---------------------------------------------------------------------------


def _reason(p: Product, dna: StyleDNA | None, main: str | None) -> str:
    liked = [t for t in p.style_tags if dna and dna.styles.get(t, 0) > 0]
    if main and main in p.style_tags:
        text = f"{p.name}: {main.replace('_', ' ')} like the rest of the room"
    elif liked:
        text = f"{p.name}: {' and '.join(t.replace('_', ' ') for t in liked)} matches your taste"
    else:
        text = f"{p.name}: fits the room and the budget"
    if len(text) > REASON_MAX or not numbers_ok(text, p):
        text = f"Fits the room and your {(main or 'chosen').replace('_', ' ')} style"
    return text


def _targets(room: Room, plan: RoomPlan) -> dict[str, float | None]:
    """Price to aim for, per piece, in each category: a share of TARGET_SPEND of the budget."""
    wanted = [n for n in plan.needs if n.target_qty]
    if plan.budget_sar is None:
        return {n.category: None for n in wanted}
    weights = {n.category: SPEND_WEIGHT.get(n.category, 3) * n.target_qty for n in wanted}
    total = sum(weights.values()) or 1
    return {c: TARGET_SPEND * plan.budget_sar * w / total / next(
        n.target_qty for n in wanted if n.category == c) for c, w in weights.items()}


def _choose(cands: list, target: float | None, wide: bool) -> str:
    """Among the best-taste tier, the piece priced closest to the target (mid-range when there
    is no budget); for storage, the widest piece within the target first."""
    top = max(c.score for c in cands)   # not cands[0]: the variety nudge may order a close one first
    tier = [c for c in cands if c.score >= top - TASTE_TIER]
    if target is None:
        by_price = sorted(tier, key=lambda c: c.price_sar)
        return by_price[len(by_price) // 2].product_id
    if wide:
        affordable = [c for c in tier if c.price_sar <= target * 1.3] or tier
        return max(affordable, key=lambda c: (c.w_cm, -abs(c.price_sar - target))).product_id
    return min(tier, key=lambda c: (abs(c.price_sar - target), c.product_id)).product_id


def fallback_picks(room: Room, catalog: Catalog | None = None) -> tuple[list[Pick], list[str]]:
    """Code-only selection: best taste per category, priced to use the budget well (wide
    wardrobes when storage comes first), then style coherence, then budget."""
    catalog = catalog or get_catalog()
    plan = room_plan(room)
    notes: list[str] = []
    dna = room.style_dna
    chosen: list[Product] = []
    pools: dict[str, list[Product]] = {}
    targets = _targets(room, plan)
    storage = bool(_flags(room) & STORAGE_WORDS)

    for need in plan.needs:
        if need.target_qty == 0:
            continue
        res = match(room, need.category, limit=50, catalog=catalog)
        pool = [catalog.get(c.product_id) for c in res.candidates]
        if res.candidates and need.category != "sofa":
            pick = _choose(res.candidates, targets.get(need.category),
                           wide=storage and need.category == "wardrobe")
            pool.sort(key=lambda p: p.product_id != pick)  # chosen one first, rest in rank order
        pools[need.category] = pool
        if not pool:
            if need.required or need.min_qty:
                notes.append(f"no {need.category} in the catalog fits this room")
            continue
        if need.category == "sofa" and plan.min_total_seats:
            seats = 0
            while seats < plan.min_total_seats and sum(p.category == "sofa" for p in chosen) < need.max_qty:
                best = max(pool, key=lambda p: (p.seats or 0, taste_score(p.style_tags, dna), -p.price_sar))
                chosen.append(best)
                seats += best.seats or 0
            if seats < plan.min_total_seats:
                notes.append(f"sofas seat {seats} of {plan.min_total_seats} guests")
        else:
            chosen += [pool[0]] * need.target_qty

    # Coherence: swap outliers for a product carrying the main style, if one exists.
    if chosen:
        main = score_set([p.product_id for p in chosen], dna, catalog).main_style
        for i, p in enumerate(chosen):
            if main not in p.style_tags and p.category != "sofa":
                alt = next((q for q in pools.get(p.category, []) if main in q.style_tags), None)
                if alt:
                    chosen = [alt if (x.product_id == p.product_id) else x for x in chosen]

    # Tone: furniture that clashes with the anchor (usually the bed) -> the best-ranked
    # same-category piece whose tone is close, at no more than 30% above the current price.
    if chosen:
        emb = catalog_embeddings()
        anchor_id, clashing = tone_check(chosen)
        if emb is not None and clashing:
            base = emb.tone(anchor_id)
            for pid in clashing:
                cur = catalog.get(pid)
                alt = next((q for q in pools.get(cur.category, []) if q.product_id != pid
                            and emb.tone(q.product_id)
                            and tone_distance(emb.tone(q.product_id), base) <= TONE_GAP
                            and q.price_sar <= cur.price_sar * 1.3), None)
                if alt:
                    chosen = [alt if x.product_id == pid else x for x in chosen]

    # Budget: cheapest loss of taste per riyal saved, until within budget.
    limit = plan.budget_sar
    while limit is not None and sum(p.price_sar for p in chosen) > limit:
        best = None
        for p in {x.product_id: x for x in chosen}.values():
            if p.category == "sofa" and plan.min_total_seats:
                continue
            n = sum(x.product_id == p.product_id for x in chosen)
            for q in pools.get(p.category, []):
                if q.price_sar < p.price_sar:
                    saving = (p.price_sar - q.price_sar) * n
                    loss = taste_score(p.style_tags, dna) - taste_score(q.style_tags, dna)
                    value = saving / (max(loss, 0) + 0.05)
                    if best is None or value > best[0]:
                        best = (value, p, q)
        if best is None:
            # Last resort: drop optional items, cheapest taste first.
            optional = [p for p in chosen if not (plan.need(p.category) and plan.need(p.category).min_qty)]
            if not optional:
                notes.append(f"over budget: no cheaper option left ({sum(p.price_sar for p in chosen):g} SAR)")
                break
            drop = min(optional, key=lambda p: taste_score(p.style_tags, dna))
            chosen.remove(drop)
            notes.append(f"left out a {drop.category} to stay within budget")
            continue
        _, p, q = best
        chosen = [q if x.product_id == p.product_id else x for x in chosen]

    main = score_set([p.product_id for p in chosen], dna, catalog).main_style if chosen else None
    return [Pick(product_id=p.product_id, reason=_reason(p, dna, main)) for p in chosen], notes


# ---------------------------------------------------------------------------
# Taste conflict
# ---------------------------------------------------------------------------

_FAMILY = {"minimal": "simple", "scandinavian": "simple", "japandi": "simple",
           "classic_gulf": "ornate", "modern_najdi": "warm", "warm_modern": "warm",
           "contemporary": "neutral"}
_CLASH = {frozenset({"simple", "ornate"})}


def taste_conflict(dna: StyleDNA | None) -> tuple[str, str] | None:
    """The two leading styles when they are close and clash (worth asking the user), else None."""
    if dna is None or len(dna.styles) < 2:
        return None
    (a, wa), (b, wb) = sorted(dna.styles.items(), key=lambda kv: (-kv[1], kv[0]))[:2]
    if wb >= 0.3 and wa - wb <= 0.15 and frozenset({_FAMILY[a], _FAMILY[b]}) in _CLASH:
        return a, b
    return None


def lead_style(dna: StyleDNA | None, lead: str) -> StyleDNA:
    """Style DNA with the user's chosen style leading (0.6) and the rest scaled into 0.4.
    Used only for picking; the Room's style_dna is never changed by the Stylist."""
    others = {k: v for k, v in (dna.styles if dna else {}).items() if k != lead}
    total = sum(others.values())
    styles = {lead: 0.6, **{k: round(0.4 * v / total, 4) for k, v in others.items()}} if total else {lead: 1.0}
    styles[lead] = round(1 - sum(v for k, v in styles.items() if k != lead), 4)
    base = dna or StyleDNA()
    return base.model_copy(update={"styles": styles})


# ---------------------------------------------------------------------------
# Answer a Solver "doesn't fit" request
# ---------------------------------------------------------------------------


class FitRequestIn(BaseModel):
    """The Solver's FitRequest (placement.py), the fields the Stylist needs."""

    model_config = ConfigDict(extra="ignore")

    item_index: int = Field(ge=0)
    category: Category
    max_w_cm: float | None = Field(default=None, gt=0)
    max_d_cm: float | None = Field(default=None, gt=0)
    along_wall: bool = True


class FitAnswer(BaseModel):
    item_index: int
    product_id: str | None       # the replacement, if any product fits the free space
    solver_ok: bool = False      # True: try_product passed every rule with it
    checked: list[str]           # ids tried with the Solver, in order
    failed_rules: dict[str, list[str]]
    message: str


def _within(p: Product, w: float | None, d: float | None, along_wall: bool) -> bool:
    if w is None or d is None:
        return False
    if p.width_cm <= w and p.depth_cm <= d:
        return True
    return not along_wall and p.depth_cm <= w and p.width_cm <= d


def answer_fit_request(room: Room, req: FitRequestIn, catalog: Catalog | None = None,
                       max_checks: int = MAX_FIT_CHECKS, check_with_solver: bool = True) -> FitAnswer:
    """Find a real product within the free space the Solver reported, same style as the
    current one (then by taste), and confirm it with try_product. Size and price stay the
    catalog's.

    try_product passes only when the whole room passes, so it can't confirm one piece while
    another piece still does not fit. When none of the checked products passes (or
    check_with_solver is False, for several requests at once), the best product within the
    free space is still returned (solver_ok False): the next Solver run decides."""
    catalog = catalog or get_catalog()
    if req.item_index >= len(room.items):
        raise ValueError(f"no item {req.item_index} in this room")
    cur_item = room.items[req.item_index]
    if cur_item.category != req.category:
        raise ValueError(f"item {req.item_index} is a {cur_item.category}, not a {req.category}")
    current = catalog.get(cur_item.product_id) if cur_item.product_id in catalog else None
    styles = set(current.style_tags) if current else set()

    res = match(room, req.category, exclude_ids=[cur_item.product_id], limit=50, catalog=catalog)
    pool = [catalog.get(c.product_id) for c in res.candidates]
    pool = [p for p in pool if _within(p, req.max_w_cm, req.max_d_cm, req.along_wall)]
    # A smaller piece: less floor than the one that did not fit, or the next try fails the same way.
    area = cur_item.w_cm * cur_item.d_cm
    pool = [p for p in pool if p.width_cm * p.depth_cm < area]
    same = [p for p in pool if styles & set(p.style_tags)]
    pool = same or pool  # same style first; any style if none is left
    ref = current.price_sar if current else 0
    pool.sort(key=lambda p: (-taste_score(p.style_tags, room.style_dna), abs(p.price_sar - ref)))

    if not pool:
        return FitAnswer(item_index=req.item_index, product_id=None, checked=[], failed_rules={},
                         message="no product of this category fits the free space")
    checked, failed = [], {}
    data = room.model_dump(by_alias=True)
    for p in (pool[:max_checks] if check_with_solver else []):
        product = {"product_id": p.product_id, "category": p.category, "w_cm": p.width_cm,
                   "d_cm": p.depth_cm, "h_cm": p.height_cm, "price_sar": p.price_sar}
        out = try_product(data, product, replace_index=req.item_index)
        checked.append(p.product_id)
        if out["fits"]:
            return FitAnswer(item_index=req.item_index, product_id=p.product_id, solver_ok=True,
                             checked=checked, failed_rules=failed, message=f"{p.name} fits")
        failed[p.product_id] = list(out["failed"])
    best = pool[0]
    why = (f"none of the {len(checked)} closest passes every rule yet" if checked
           else "not checked alone (other pieces change too)")
    return FitAnswer(item_index=req.item_index, product_id=best.product_id, solver_ok=False,
                     checked=checked, failed_rules=failed,
                     message=f"{best.name} fits the free space; {why}: the next layout decides")


# ---------------------------------------------------------------------------
# LLM tools
# ---------------------------------------------------------------------------


class SubmitSelectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    picks: list[Pick] = Field(min_length=1, max_length=20,
                              description="Every product to buy, repeated for quantity (two nightstands = two picks).")


class RoomPlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")


@tool(
    name="get_room_plan",
    description=("Categories and quantities this room needs (min, max), the budget for items to buy, "
                 "seats needed for guests, and the products the user already owns."),
    input=RoomPlanIn,
    output=RoomPlan,
)
def get_room_plan(args: RoomPlanIn) -> RoomPlan:
    return room_plan(current_room())


@tool(
    name="submit_selection",
    description=("Submit the full product selection for the room. It is checked against the catalog, "
                 "the room size, the plan and the budget. If ok is false, fix every problem and submit again."),
    input=SubmitSelectionIn,
    output=SelectionCheck,
)
def submit_selection(args: SubmitSelectionIn) -> SelectionCheck:
    return check_selection(current_room(), args.picks)


@tool(
    name="find_fitting_replacement",
    description=("For a Solver 'does not fit' request: a real product of the same category within the "
                 "free space, same style when possible, checked by re-solving the room "
                 "(solver_ok false: it fits the space but the room does not pass every rule yet)."),
    input=FitRequestIn,
    output=FitAnswer,
)
def find_fitting_replacement(args: FitRequestIn) -> FitAnswer:
    try:
        return answer_fit_request(current_room(), args)
    except ValueError as e:  # wrong index or category: the LLM can retry
        raise ToolInputError(f"find_fitting_replacement: {e}") from e
