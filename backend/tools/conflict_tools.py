"""
conflict_tools.py

Owner: Person 4 (Space)
Purpose: The tools the Coordinator agent (Claude) uses on screen 5 when the Solver says some
pieces do not fit. The agent only chooses: which piece the Stylist should look again for (and
how small), and what to tell the user. It never picks a product: the Stylist does, from the
fit requests decide() sends. Every size comes from the Solver or the catalog, never from the model.
Reads (Room state): room, intake, items, checks (through the current ConflictTurn)
Writes (Room state): nothing. decide() leaves a plan on the turn: the fit requests for the
Stylist (same format as the Solver's FitRequest.as_dict(), so the Stylist reads them as before)
and the lines screen 5 shows.

    catalog_fits   how many real products of a category fit a space, and the smallest ones
                   (Shaden's matching: backend/tools/matching.py)
    try_without    re-solve the room without one piece: does everything else fit then?
    try_swap       re-solve with one piece swapped for a real catalog product
    decide         the final plan: which pieces to ask the Stylist for, and what to say

try_without / try_swap run the Solver, so they are limited to MAX_SOLVES per conflict.
A piece the user owns (intake.keep_items) is never dropped or swapped.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.schemas.room import Room
from backend.tools.coordinator_tools import CATEGORIES
from backend.tools.edits import _ranked, load_catalog
from backend.tools.solver.placement import WALL_CATS, solve
from backend.tools.solver.stylist_api import try_product

MAX_ASKS = 3          # fit requests sent to the Stylist (the graph tries 3 times)
MAX_LINES = 3         # lines on screen 5
MAX_SOLVES = 3        # try_without + try_swap calls per conflict (each runs the Solver)
SMALLEST = 3          # products listed by catalog_fits
SOLVE_ITERS = 2500    # a lighter search for the what-if checks


@dataclass
class Plan:
    """What the Coordinator decided: fit requests for the Stylist and lines for screen 5."""
    requests: list[dict]
    lines: list[str]
    used_llm: bool = False
    tools: list[str] = field(default_factory=list)


@dataclass
class ConflictTurn:
    """One Solver result that does not fit, and what the tools found about it."""
    room: Room                     # the Room the Solver was given
    solved: dict                   # solve(...)["room"]: positions and checks
    fit_requests: list             # the Solver's FitRequest objects
    catalog: list[dict] | None = None
    solves: int = 0
    passed: dict[int, dict] = field(default_factory=dict)   # item_index -> product that passed try_swap
    dropped_ok: set[int] = field(default_factory=set)       # items whose removal makes everything fit
    plan: Plan | None = None
    outputs: list[Any] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)

    def products(self) -> list[dict]:
        if self.catalog is None:
            self.catalog = load_catalog()
        return self.catalog

    def owned(self) -> set[int]:
        keep = set((self.room.intake.keep_items if self.room.intake else None) or [])
        return {i for i, it in enumerate(self.room.items) if it.product_id in keep}

    def request_for(self, index: int):
        return next((r for r in self.fit_requests if r.item_index == index), None)


# ------------------------------------------------------------------------- inputs


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CatalogFitsIn(_In):
    category: str
    max_w_cm: float = Field(gt=0)
    max_d_cm: float = Field(gt=0)


class TryWithoutIn(_In):
    item_index: int = Field(ge=0)


class TrySwapIn(_In):
    item_index: int = Field(ge=0)
    product_id: str = Field(pattern=r"^p_\d{4}$")


class AskIn(_In):
    item_index: int = Field(ge=0)
    size_from: Literal["solver_space", "tested_product"]


class DecideIn(_In):
    asks: list[AskIn] = Field(min_length=1, max_length=MAX_ASKS)
    say: list[str] = Field(min_length=1, max_length=MAX_LINES)


# ------------------------------------------------------------------------- tool definitions


def _obj(props: dict, description: str | None = None) -> dict:
    out = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    if description:
        out["description"] = description
    return out


TOOLS: list[dict] = [
    {
        "name": "catalog_fits",
        "description": ("How many real catalog products of one category (for this room type) fit within a width "
                        "and depth in cm, and the smallest ones. Use it to see whether asking the Stylist for a "
                        "smaller piece can work at all."),
        "strict": True,
        "input_schema": _obj({"category": {"type": "string"}, "max_w_cm": {"type": "number"},
                              "max_d_cm": {"type": "number"}}),
    },
    {
        "name": "try_without",
        "description": ("Re-solve the room without one piece (by item_index). Says whether every design rule "
                        "passes then. Use it to judge leaving a less important piece out. Runs the Solver: at "
                        f"most {MAX_SOLVES} of try_without + try_swap in total."),
        "strict": True,
        "input_schema": _obj({"item_index": {"type": "integer"}}),
    },
    {
        "name": "try_swap",
        "description": ("Re-solve the room with one piece (item_index) swapped for a real catalog product "
                        "(product_id from catalog_fits), at its real size. Says whether every rule passes. Use it "
                        "to check that shrinking a less important piece makes room for a more important one. "
                        f"Runs the Solver: at most {MAX_SOLVES} of try_without + try_swap in total."),
        "strict": True,
        "input_schema": _obj({"item_index": {"type": "integer"}, "product_id": {"type": "string"}}),
    },
    {
        "name": "decide",
        "description": (
            "Your final plan. asks: 1-3 pieces the Stylist should replace with a smaller real product. "
            "size_from 'solver_space' = the free space the Solver found for that piece (only for a piece in "
            "does_not_fit); 'tested_product' = the size of the product that passed try_swap for that piece. "
            "say: 1-3 short lines for the user on screen 5 (under 140 characters each, in the user's language), "
            "saying what does not fit and why you chose this, using only numbers from the facts and the tools. "
            "If a piece is better left out, say so and that the user can remove it in the chat."),
        "strict": True,
        "input_schema": _obj({
            "asks": {"type": "array", "items": _obj({
                "item_index": {"type": "integer"},
                "size_from": {"type": "string", "enum": ["solver_space", "tested_product"]},
            })},
            "say": {"type": "array", "items": {"type": "string"}},
        }),
    },
]
TOOL_NAMES = [t["name"] for t in TOOLS]


# ------------------------------------------------------------------------- facts


def _space(options) -> list[dict]:
    return [{"w_cm": round(float(w)), "d_cm": round(float(d))} for w, d in list(options or [])[:3]]


def conflict_facts(t: ConflictTurn) -> dict:
    """Everything the agent may know about this conflict, from the Room state and the Solver only."""
    r, intake = t.room.room, t.room.intake
    owned = t.owned()
    placed = t.solved["items"]
    return {
        "room": {"type": r.type, "width_cm": r.width_cm, "length_cm": r.length_cm},
        "intake": None if intake is None else {
            "users": intake.users, "budget_sar": intake.budget_sar, "priorities": intake.priorities},
        "pieces": [{"item_index": i, "category": it.category, "product_id": it.product_id,
                    "w_cm": it.w_cm, "d_cm": it.d_cm, "price_sar": it.price_sar,
                    "placed": placed[i].get("x_cm") is not None, "user_owned": i in owned}
                   for i, it in enumerate(t.room.items)],
        "failed_rules": t.solved["checks"]["failed"],
        "does_not_fit": [{"item_index": f.item_index, "category": f.category,
                          "current_w_cm": f.current_w_cm, "current_d_cm": f.current_d_cm,
                          "max_w_cm": f.max_w_cm, "max_d_cm": f.max_d_cm,
                          "free_space_now": _space(f.space_options),
                          "free_space_if_others_move": _space(f.room_space_options),
                          "solver_says": f.message} for f in t.fit_requests],
    }


# ------------------------------------------------------------------------- what the tools do


def _fits(p: dict, w: float, d: float) -> bool:
    if p["category"] in WALL_CATS:
        return p["w_cm"] <= w and p["d_cm"] <= d
    return (p["w_cm"] <= w and p["d_cm"] <= d) or (p["d_cm"] <= w and p["w_cm"] <= d)


def _catalog_fits(t: ConflictTurn, a: CatalogFitsIn) -> dict:
    """Which real products could the Stylist find in that space? The candidates come from
    Shaden's matching (backend/tools/matching.py, through edits._ranked: the room type, the
    room's size limits, ranked by style then price), the same search the Stylist and the edit
    chat use. Here they are only counted and the smallest shown: the Stylist still picks."""
    rt = t.room.room.type
    if a.category not in CATEGORIES:
        return {"error": f"unknown category {a.category!r}: use one of {', '.join(CATEGORIES)}"}
    rows = _ranked(t.products(), t.room, a.category)
    if not rows:
        return {"error": f"no {a.category} in the catalog for a {rt}"}
    ok = sorted((p for p in rows if _fits(p, a.max_w_cm, a.max_d_cm)), key=lambda p: (p["w_cm"] * p["d_cm"], p["price_sar"]))
    return {"category": a.category, "fit": len(ok), "of": len(rows),
            "smallest": [{"product_id": p["product_id"], "name": p.get("name", ""), "w_cm": p["w_cm"],
                          "d_cm": p["d_cm"], "price_sar": p["price_sar"]} for p in ok[:SMALLEST]]}


def _check_index(t: ConflictTurn, i: int) -> str | None:
    if i >= len(t.room.items):
        return f"no piece {i}: the room has {len(t.room.items)}"
    if i in t.owned():
        return f"piece {i} is the user's own: it is never dropped or swapped"
    if t.solves >= MAX_SOLVES:
        return "no more what-if checks for this conflict: decide now"
    return None


def _try_without(t: ConflictTurn, a: TryWithoutIn) -> dict:
    err = _check_index(t, a.item_index)
    if err:
        return {"error": err}
    t.solves += 1
    data = copy.deepcopy(t.room.model_dump(by_alias=True))
    gone = data["items"].pop(a.item_index)
    for it in data["items"]:  # every piece but the user's own is placed again
        if it["product_id"] not in ((data.get("intake") or {}).get("keep_items") or []):
            it["x_cm"] = it["y_cm"] = it["rotation_deg"] = None
    checks = solve(data, seed=0, iters=SOLVE_ITERS, diagnose_failures=False)["room"]["checks"]
    if checks["all_rules_pass"]:
        t.dropped_ok.add(a.item_index)
    return {"without": f"{gone['category']} {gone['product_id']}", "all_rules_pass": checks["all_rules_pass"],
            "failed_rules": checks["failed"], "saves_sar": gone["price_sar"]}


def _try_swap(t: ConflictTurn, a: TrySwapIn) -> dict:
    err = _check_index(t, a.item_index)
    if err:
        return {"error": err}
    p = next((p for p in t.products() if p["product_id"] == a.product_id), None)
    if p is None:
        return {"error": f"{a.product_id} is not in the catalog"}
    if p["category"] != t.room.items[a.item_index].category:
        return {"error": f"{a.product_id} is a {p['category']}, piece {a.item_index} is a "
                         f"{t.room.items[a.item_index].category}"}
    t.solves += 1
    out = try_product(t.room.model_dump(by_alias=True), p, replace_index=a.item_index)
    if out["fits"]:
        t.passed[a.item_index] = p
    return {"swapped": f"{p['category']} {p['product_id']} ({p['w_cm']:g} x {p['d_cm']:g} cm, {p['price_sar']:g} SAR)",
            "all_rules_pass": out["fits"], "failed_rules": out["failed"]}


def _ask(t: ConflictTurn, a: AskIn) -> tuple[dict | None, str | None]:
    """One decided ask -> a fit request in the Solver's own format, or why it cannot be sent."""
    if a.item_index >= len(t.room.items):
        return None, f"no piece {a.item_index}"
    if a.item_index in t.owned():
        return None, f"piece {a.item_index} is the user's own: the Stylist never replaces it"
    it = t.room.items[a.item_index]
    if a.size_from == "solver_space":
        req = t.request_for(a.item_index)
        if req is None:
            return None, (f"the Solver has no free space for piece {a.item_index}: use 'tested_product' after "
                          f"a try_swap that passes, or ask for a piece in does_not_fit")
        return req.as_dict(), None
    p = t.passed.get(a.item_index)
    if p is None:
        return None, f"no product passed try_swap for piece {a.item_index}"
    return {"item_index": a.item_index, "category": it.category, "max_w_cm": float(p["w_cm"]),
            "max_d_cm": float(p["d_cm"]), "along_wall": it.category in WALL_CATS,
            "message": f"Coordinator: a smaller {it.category} makes room for the rest",
            "product_id": it.product_id, "current_w_cm": it.w_cm, "current_d_cm": it.d_cm,
            "failed_rules": [], "space_options": [[p["w_cm"], p["d_cm"]]], "room_space_options": []}, None


def _decide(t: ConflictTurn, a: DecideIn) -> dict:
    requests, errors = [], []
    for ask in a.asks:
        req, err = _ask(t, ask)
        if err:
            errors.append(err)
        elif all(r["item_index"] != req["item_index"] for r in requests):
            requests.append(req)
    if errors:
        return {"error": "; ".join(errors)}
    lines = [" ".join(s.split()) for s in a.say if s.strip()]
    if not lines:
        return {"error": "say at least one line for the user"}
    t.plan = Plan(requests, lines)
    return {"decided": True, "asks": len(requests)}


_RUN = {"catalog_fits": (CatalogFitsIn, _catalog_fits), "try_without": (TryWithoutIn, _try_without),
        "try_swap": (TrySwapIn, _try_swap), "decide": (DecideIn, _decide)}


def run_tool(t: ConflictTurn, name: str, args: Any) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON text for the model, is_error)."""
    t.calls.append(name)
    if name not in _RUN:
        return json.dumps({"error": f"unknown tool {name!r}"}), True
    model, fn = _RUN[name]
    try:
        out = fn(t, model.model_validate(args or {}))
    except ValidationError as e:
        return json.dumps({"error": "invalid input", "details": e.errors(include_url=False)}, default=str), True
    if "error" not in out:
        t.outputs.append(out)
    return json.dumps(out, ensure_ascii=False, default=str), "error" in out
