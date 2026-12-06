"""
budget.py

Owner: Shaden (Products)
Purpose: Budget: total vs limit, cheaper alternatives with the same style and fit.
Reads (Room state): items, intake (budget_sar, keep_items), room, style_dna
Writes (Room state): budget

Rules:
- Every price comes from the catalog. An item whose price differs from the catalog is
  a bug upstream, so `room_total` raises instead of guessing which one is right.
- Items the user already owns (intake.keep_items) cost nothing and are never swapped.
- A suggestion is a cheaper verified product of the same category, for this room type,
  sharing at least one style tag with the product it replaces, and fitting the same space:
  either no bigger in width and depth (fit="smaller"), or confirmed by the Solver's
  try_product (fit="solver"). Identical products (two nightstands) are swapped together.

Shape of one `budget.suggestions` entry (to be added to docs/API.md):
    {"product_id": "p_0003", "item_indexes": [1, 2], "category": "nightstand",
     "alternative_id": "p_3015", "alternative_name": "Oak nightstand small",
     "alternative_url": "https://www.abyat.com/...", "alternative_image_url": "https://...jpg",
     "price_sar": 349, "alternative_price_sar": 199,
     "saving_sar": 300, "shared_styles": ["japandi"], "fit": "smaller",
     "reason": "Same japandi style, 300 SAR less for 2 items, no bigger than the current one"}
"""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.room import PRODUCT_ID_PATTERN, Budget, Category, Room
from backend.tools.catalog import Catalog, Product, get_catalog
from backend.tools.matching import current_room, match, to_item
from backend.tools.registry import tool
from backend.tools.solver.stylist_api import try_product

MAX_SOLVER_CHECKS = 3  # try_product re-solves the whole room (seconds each): keep it rare
NEAR_BUDGET = 0.9      # cheaper swaps are only suggested from this share of the budget up


class PriceMismatchError(ValueError):
    """An item's price or size in the Room differs from the catalog."""


# ---------------------------------------------------------------------------
# Shapes
# ---------------------------------------------------------------------------


class Suggestion(BaseModel):
    """One entry of budget.suggestions. Every number is from the catalog."""

    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(pattern=PRODUCT_ID_PATTERN)       # current product
    item_indexes: list[int] = Field(min_length=1)              # positions in room.items
    category: Category
    alternative_id: str = Field(pattern=PRODUCT_ID_PATTERN)
    alternative_name: str                                      # catalog name, url and image,
    alternative_url: str                                       # so the screen can show it
    alternative_image_url: str                                 # without another request
    price_sar: float = Field(gt=0)                             # one current product
    alternative_price_sar: float = Field(gt=0)                 # one alternative
    saving_sar: float = Field(gt=0)                            # for all item_indexes together
    shared_styles: list[str] = Field(min_length=1)
    fit: Literal["smaller", "solver"]
    reason: str


class BudgetReport(BaseModel):
    total_sar: float = Field(ge=0)
    limit_sar: float | None
    within_budget: bool | None        # None when the user gave no budget
    over_by_sar: float = Field(ge=0)
    owned_items: list[str]            # product ids the user keeps: not counted
    suggestions: list[Suggestion]
    total_if_all_applied_sar: float = Field(ge=0)
    notes: list[str] = Field(default_factory=list)

    def to_budget(self) -> Budget | None:
        """The Room's `budget` part, or None when there is no budget to compare against."""
        if self.limit_sar is None:
            return None
        return Budget(total_sar=self.total_sar, limit_sar=self.limit_sar,
                      suggestions=[s.model_dump() for s in self.suggestions])


# ---------------------------------------------------------------------------
# Totals
# ---------------------------------------------------------------------------


def _owned(room: Room) -> set[str]:
    return set(room.intake.keep_items) if room.intake else set()


def room_total(room: Room, catalog: Catalog | None = None) -> float:
    """Sum of catalog prices of the items to buy (owned items excluded)."""
    catalog = catalog or get_catalog()
    owned = _owned(room)
    total = 0.0
    for i, it in enumerate(room.items):
        if it.product_id in owned:
            continue
        p = catalog.get(it.product_id)
        if (it.price_sar, it.w_cm, it.d_cm, it.h_cm) != (
                p.price_sar, p.width_cm, p.depth_cm, p.height_cm):
            raise PriceMismatchError(
                f"item {i} ({it.product_id}) does not match the catalog: "
                f"{it.price_sar} SAR {it.w_cm}x{it.d_cm}x{it.h_cm} vs "
                f"{p.price_sar} SAR {p.width_cm}x{p.depth_cm}x{p.height_cm}"
            )
        total += p.price_sar
    return round(total, 2)


# ---------------------------------------------------------------------------
# Cheaper alternatives
# ---------------------------------------------------------------------------


def _solver_fits(room: Room, alt: Product, index: int) -> bool:
    product = {"product_id": alt.product_id, "category": alt.category, "w_cm": alt.width_cm,
               "d_cm": alt.depth_cm, "h_cm": alt.height_cm, "price_sar": alt.price_sar}
    return bool(try_product(room.model_dump(by_alias=True), product, replace_index=index)["fits"])


def _reason(shared: list[str], saving: float, count: int, fit: str) -> str:
    items = f" for {count} items" if count > 1 else ""
    space = "no bigger than the current one" if fit == "smaller" else "the layout still passes every rule"
    return f"Same {' / '.join(shared)} style, {saving:g} SAR less{items}, {space}"


def cheaper_alternatives(
    room: Room,
    *,
    max_suggestions: int = 3,
    check_fit: bool = True,
    catalog: Catalog | None = None,
) -> tuple[list[Suggestion], list[str]]:
    """Best cheaper swap per distinct product, biggest saving first.

    check_fit=False skips the Solver: only alternatives no bigger than the current product
    are offered (always safe, and fast).
    """
    catalog = catalog or get_catalog()
    owned = _owned(room)
    notes: list[str] = []

    groups: dict[str, list[int]] = defaultdict(list)
    for i, it in enumerate(room.items):
        if it.product_id not in owned:
            groups[it.product_id].append(i)

    # Cheap candidates first, per group: same category, room type, size limits, cheaper,
    # verified, at least one shared style. Ranked by taste, then price (from match()).
    options: list[tuple[str, list[int], Product, list[Product]]] = []
    for pid, idx in groups.items():
        current = catalog.get(pid)
        res = match(room, current.category, max_price_sar=current.price_sar - 0.01,
                    exclude_ids=[pid], limit=50, catalog=catalog)
        alts = [catalog.get(c.product_id) for c in res.candidates]
        alts = [a for a in alts if set(a.style_tags) & set(current.style_tags)]
        if alts:
            options.append((pid, idx, current, alts))

    # Biggest possible saving first, so the Solver budget goes where it matters most.
    options.sort(key=lambda o: -(o[2].price_sar - min(a.price_sar for a in o[3])) * len(o[1]))

    suggestions: list[Suggestion] = []
    solver_calls = 0
    for pid, idx, current, alts in options:
        if len(suggestions) >= max_suggestions:
            break
        chosen, fit = None, None
        for alt in alts:
            if alt.width_cm <= current.width_cm and alt.depth_cm <= current.depth_cm:
                chosen, fit = alt, "smaller"
                break
            if check_fit and solver_calls < MAX_SOLVER_CHECKS and len(idx) == 1:
                solver_calls += 1
                if _solver_fits(room, alt, idx[0]):
                    chosen, fit = alt, "solver"
                    break
        if chosen is None:
            continue
        shared = [t for t in current.style_tags if t in chosen.style_tags]
        saving = round((current.price_sar - chosen.price_sar) * len(idx), 2)
        suggestions.append(Suggestion(
            product_id=pid, item_indexes=idx, category=current.category,
            alternative_id=chosen.product_id, alternative_name=chosen.name,
            alternative_url=chosen.url, alternative_image_url=chosen.image_url,
            price_sar=current.price_sar,
            alternative_price_sar=chosen.price_sar, saving_sar=saving,
            shared_styles=shared, fit=fit, reason=_reason(shared, saving, len(idx), fit),
        ))
    if solver_calls >= MAX_SOLVER_CHECKS:
        notes.append(f"stopped after {MAX_SOLVER_CHECKS} Solver checks; more swaps may exist")
    suggestions.sort(key=lambda s: -s.saving_sar)
    return suggestions, notes


def budget_report(
    room: Room,
    *,
    max_suggestions: int = 3,
    check_fit: bool = True,
    only_near_budget: bool = True,
    catalog: Catalog | None = None,
) -> BudgetReport:
    """Total vs budget. Cheaper swaps are suggested only when the room is over the budget or
    close to it (NEAR_BUDGET); with plenty left, or no budget, there is nothing to save for.
    only_near_budget=False always looks for swaps (tests, tools that ask for them)."""
    catalog = catalog or get_catalog()
    total = room_total(room, catalog)
    limit = room.intake.budget_sar if room.intake else None
    near = limit is not None and total >= NEAR_BUDGET * limit
    if near or not only_near_budget:
        suggestions, notes = cheaper_alternatives(
            room, max_suggestions=max_suggestions, check_fit=check_fit, catalog=catalog)
    else:
        suggestions, notes = [], ["well within budget: no cheaper swaps suggested"]
    if limit is None:
        notes.append("no budget given yet")
    after = round(total - sum(s.saving_sar for s in suggestions), 2)
    if limit is not None and total > limit and after > limit:
        notes.append(f"still {after - limit:g} SAR over budget after every suggestion")
    return BudgetReport(
        total_sar=total,
        limit_sar=limit,
        within_budget=None if limit is None else total <= limit,
        over_by_sar=0 if limit is None else round(max(0.0, total - limit), 2),
        owned_items=sorted(_owned(room) & {it.product_id for it in room.items}),
        suggestions=suggestions,
        total_if_all_applied_sar=after,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Applying a swap (shopping screen, after the user picks a suggestion)
# ---------------------------------------------------------------------------


class SwapError(ValueError):
    """The swap breaks a rule (style, price, category, ...). `code` is the API error code."""

    def __init__(self, message: str, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def apply_swap(
    room: Room, product_id: str, alternative_id: str, catalog: Catalog | None = None
) -> tuple[Room, str]:
    """Replace every item of `product_id` with `alternative_id`. Returns (new room, fit).

    The same rules as the suggestions are checked again, so any client request is safe.
    fit="smaller": items keep their positions (a smaller footprint at the same centre).
    fit="solver": the room is re-solved by the Solver with the new product.
    Size and price of the new items are copied from the catalog. `budget` is not updated here.
    """
    catalog = catalog or get_catalog()
    if product_id in _owned(room):
        raise SwapError(f"{product_id} is the user's own item and is never swapped")
    idx = [i for i, it in enumerate(room.items) if it.product_id == product_id]
    if not idx:
        raise SwapError(f"{product_id} is not in this room")
    if alternative_id not in catalog:
        raise SwapError(f"unknown product {alternative_id}")
    current, alt = catalog.get(product_id), catalog.get(alternative_id)

    shared = [t for t in current.style_tags if t in alt.style_tags]
    problems = [
        msg for bad, msg in (
            (alt.category != current.category, f"{alternative_id} is a {alt.category}, not a {current.category}"),
            (not alt.verified, f"{alternative_id} is not verified yet"),
            (not alt.suits_room(room.room.type), f"{alternative_id} is not for a {room.room.type}"),
            (alt.price_sar >= current.price_sar, f"{alternative_id} is not cheaper"),
            (not shared, f"{alternative_id} shares no style with {product_id}"),
        ) if bad
    ]
    if problems:
        raise SwapError("; ".join(problems))

    saving = (current.price_sar - alt.price_sar) * len(idx)
    if alt.width_cm <= current.width_cm and alt.depth_cm <= current.depth_cm:
        fit = "smaller"
    elif len(idx) > 1:
        raise SwapError(f"{alternative_id} is bigger: swap identical items one at a time", "no_fit")
    else:
        fit = "solver"
    reason = _reason(shared, round(saving, 2), len(idx), fit)

    if fit == "smaller":
        items = list(room.items)
        for i in idx:
            old = items[i]
            new = to_item(alt.product_id, reason, catalog)
            items[i] = new.model_copy(update={
                "x_cm": old.x_cm, "y_cm": old.y_cm, "rotation_deg": old.rotation_deg})
        data = room.model_dump(by_alias=True)
        data["items"] = [it.model_dump() for it in items]
        return Room.model_validate(data), fit

    product = {"product_id": alt.product_id, "category": alt.category, "w_cm": alt.width_cm,
               "d_cm": alt.depth_cm, "h_cm": alt.height_cm, "price_sar": alt.price_sar,
               "reason": reason}
    res = try_product(room.model_dump(by_alias=True), product, replace_index=idx[0])
    if not res["fits"]:
        raise SwapError(f"{alternative_id} does not fit: {', '.join(res['failed'])}", "no_fit")
    return Room.model_validate(res["room"]), fit


# ---------------------------------------------------------------------------
# LLM tool
# ---------------------------------------------------------------------------


class CheckBudgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_suggestions: int = Field(default=3, ge=0, le=10,
                                 description="How many cheaper swaps to suggest (0 = total only).")


@tool(
    name="check_budget",
    description=(
        "Total price of the current room's selection vs the user's budget (catalog prices, "
        "owned items not counted), plus cheaper swaps in the same style that fit the same space. "
        "Quote the numbers exactly as returned."
    ),
    input=CheckBudgetIn,
    output=BudgetReport,
)
def check_budget(args: CheckBudgetIn) -> BudgetReport:
    return budget_report(current_room(), max_suggestions=args.max_suggestions)
