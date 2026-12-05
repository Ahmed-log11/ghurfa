"""
shopping.py

Owner: Shaden (Products)
Purpose: GET /rooms/{id}/shopping, POST /rooms/{id}/shopping/swap (screen 7).
Writes (Room state): budget, items (swap only)

Every price, size and link comes from the catalog (backend/tools/catalog.py).
Suggestions here skip the Solver (only alternatives no bigger than the current product),
so the screen loads fast; a swap the client sends is checked again in full before it is saved.
"""

from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from backend.app import store
from backend.app.errors import ApiError
from backend.app.routes.auth import current_user
from backend.schemas.api import ErrorResponse, User
from backend.schemas.room import PRODUCT_ID_PATTERN, Category, Room
from backend.tools.budget import SwapError, Suggestion, apply_swap, budget_report
from backend.tools.catalog import get_catalog

router = APIRouter(prefix="/rooms", tags=["shopping"])

MAX_SUGGESTIONS = 3


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class ShoppingLine(BaseModel):
    """One product on the list; identical items are one line with qty > 1."""

    product_id: str
    name: str
    category: Category
    store: str
    qty: int = Field(ge=1)
    item_indexes: list[int]
    unit_price_sar: float
    line_total_sar: float
    w_cm: float
    d_cm: float
    h_cm: float
    url: str
    image_file: str
    image_url: str
    owned: bool = False   # the user's own item: shown, not priced


class StoreGroup(BaseModel):
    store: str
    subtotal_sar: float
    lines: list[ShoppingLine]


class ShoppingList(BaseModel):
    room_id: str
    stores: list[StoreGroup]          # to buy, grouped by store, biggest subtotal first
    owned: list[ShoppingLine]         # kept items (intake.keep_items), price not counted
    total_sar: float
    limit_sar: float | None
    remaining_sar: float | None       # limit - total; negative when over budget
    within_budget: bool | None
    suggestions: list[Suggestion]


class SwapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(pattern=PRODUCT_ID_PATTERN)       # current product in the room
    alternative_id: str = Field(pattern=PRODUCT_ID_PATTERN)   # usually from suggestions


class SwapResponse(BaseModel):
    fit: str          # "smaller" or "solver" (see docs/API.md, budget.suggestions)
    saving_sar: float
    shopping: ShoppingList


# ---------------------------------------------------------------------------
# Building the list
# ---------------------------------------------------------------------------


def shopping_list(room: Room) -> ShoppingList:
    catalog = get_catalog()
    owned_ids = set(room.intake.keep_items) if room.intake else set()
    groups: dict[str, list[int]] = defaultdict(list)
    for i, it in enumerate(room.items):
        groups[it.product_id].append(i)

    to_buy: dict[str, list[ShoppingLine]] = defaultdict(list)
    owned: list[ShoppingLine] = []
    for pid, idx in groups.items():
        p = catalog.get(pid)
        is_owned = pid in owned_ids
        line = ShoppingLine(
            product_id=pid, name=p.name, category=p.category, store=p.store, qty=len(idx),
            item_indexes=idx, unit_price_sar=p.price_sar,
            line_total_sar=0 if is_owned else round(p.price_sar * len(idx), 2),
            w_cm=p.width_cm, d_cm=p.depth_cm, h_cm=p.height_cm, url=p.url,
            image_file=p.image_file, image_url=p.image_url, owned=is_owned,
        )
        (owned if is_owned else to_buy[p.store]).append(line)

    stores = [
        StoreGroup(store=s, subtotal_sar=round(sum(l.line_total_sar for l in lines), 2), lines=lines)
        for s, lines in to_buy.items()
    ]
    stores.sort(key=lambda g: (-g.subtotal_sar, g.store))

    report = budget_report(room, max_suggestions=MAX_SUGGESTIONS, check_fit=False, catalog=catalog)
    limit = report.limit_sar
    return ShoppingList(
        room_id=room.id, stores=stores, owned=owned, total_sar=report.total_sar,
        limit_sar=limit,
        remaining_sar=None if limit is None else round(limit - report.total_sar, 2),
        within_budget=report.within_budget, suggestions=report.suggestions,
    )


def _with_budget(room: Room) -> Room:
    report = budget_report(room, max_suggestions=MAX_SUGGESTIONS, check_fit=False)
    return room.model_copy(update={"budget": report.to_budget()})


def _missing_products(room: Room) -> None:
    catalog = get_catalog()
    missing = sorted({it.product_id for it in room.items if it.product_id not in catalog})
    if missing:
        raise ApiError(409, "invalid_request",
                       f"products not in the catalog ({catalog.source.name}): {', '.join(missing)}")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.get(
    "/{room_id}/shopping",
    response_model=ShoppingList,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
               409: {"model": ErrorResponse}},
)
def get_shopping(room_id: str, user: User = Depends(current_user)) -> ShoppingList:
    room = store.get_room_for_user(room_id, user.id)
    _missing_products(room)
    return shopping_list(room)


@router.post(
    "/{room_id}/shopping/swap",
    response_model=SwapResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse},
               409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def swap(room_id: str, body: SwapRequest, user: User = Depends(current_user)) -> SwapResponse:
    """The user's click on a suggestion is the confirmation: the swap is saved right away.
    Only the room's owner can see or change it (someone else's room is a 404)."""
    room = store.get_room_for_user(room_id, user.id)
    _missing_products(room)
    before = shopping_list(room).total_sar
    try:
        new_room, fit = apply_swap(room, body.product_id, body.alternative_id)
    except SwapError as e:
        status = 409 if e.code == "no_fit" else 422
        raise ApiError(status, e.code, str(e)) from e
    saved = store.save_room(_with_budget(new_room))
    shopping = shopping_list(saved)
    return SwapResponse(fit=fit, saving_sar=round(before - shopping.total_sar, 2), shopping=shopping)
