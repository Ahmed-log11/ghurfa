"""
coordinator_tools.py

Owner: Person 4 (Space)
Purpose: The tools the Coordinator agent (Claude) may call. The LLM only chooses a tool and
its arguments; every number in a result comes from the Room state, the catalog and the Solver.
Reads (Room state): everything (through the current Turn)
Writes (Room state): nothing. A tool leaves its result on the Turn; the /edit route decides
what to save, and nothing in the design changes before the user confirms.

    get_room          the room as it is now: size, openings, pieces, rules, intake
    search_catalog    real products for a category, filtered by price, size and style
                      (TEMPORARY: see _search)
    save_answers      intake answers the user gave in words (who, budget, priorities)
    propose_changes   1-3 changes, solved together by the Solver, held for the user's yes
    answer_pending    the user's yes / no to the change that is waiting

Tool definitions are plain Anthropic tool dicts with strict schemas (every field required,
null where optional, no extra fields), so the model's arguments always match. Inputs are
validated again with Pydantic before a tool runs; a bad input goes back as an error the
model can fix.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.graph.guardrails import ProposedChange
from backend.nodes.intake_questions import IntakeAnswers, missing, to_intake
from backend.schemas.room import Intake, Room
from backend.tools.edits import KINDS, WALLS, EditRequest, Proposal, load_catalog, propose_request
from backend.tools.solver.rules import check

CATEGORIES = ["bed", "wardrobe", "nightstand", "sofa", "table", "rug", "lighting", "decor",
              "desk_chair", "prayer_mat", "tv_unit", "desk"]
STYLES = ["modern_najdi", "minimal", "classic_gulf", "japandi", "contemporary", "warm_modern", "scandinavian"]
WHO = ["me", "couple", "kids", "guests"]
PRIORITIES = ["storage", "cozy", "work_desk", "lighting", "space"]
MAX_CHANGES = 3        # changes in one proposal
SEARCH_LIMIT = 8       # products returned by one search


# ------------------------------------------------------------------------- the current turn


@dataclass
class Turn:
    """One user message: the room it is about, and what the tools produced for it."""
    room: Room
    catalog: list[dict] | None = None
    pending: list[ProposedChange] | None = None   # a change already waiting for the user's answer
    intake: Intake | None = None                   # set by save_answers
    proposal: Proposal | None = None               # set by propose_changes
    decision: bool | None = None                   # set by answer_pending
    outputs: list[Any] = field(default_factory=list)   # every tool result, for the number check
    calls: list[str] = field(default_factory=list)     # tool names, in order (logs, the chat script)

    def products(self) -> list[dict]:
        if self.catalog is None:
            self.catalog = load_catalog()
        return self.catalog


# ------------------------------------------------------------------------- inputs


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GetRoomIn(_In):
    pass


class SearchIn(_In):
    category: Literal[tuple(CATEGORIES)]  # type: ignore[valid-type]
    max_price_sar: float | None = Field(default=None, gt=0)
    min_price_sar: float | None = Field(default=None, ge=0)
    max_width_cm: float | None = Field(default=None, gt=0)
    max_depth_cm: float | None = Field(default=None, gt=0)
    style: Literal[tuple(STYLES)] | None = None  # type: ignore[valid-type]


class SaveAnswersIn(_In):
    who: list[Literal[tuple(WHO)]] = Field(default_factory=list)  # type: ignore[valid-type]
    budget_sar: float | None = Field(default=None, ge=1000, le=60000)
    priorities: list[Literal[tuple(PRIORITIES)]] = Field(default_factory=list)  # type: ignore[valid-type]


class ChangeIn(_In):
    kind: Literal[KINDS]  # type: ignore[valid-type]
    category: Literal[tuple(CATEGORIES)] | None = None  # type: ignore[valid-type]
    wall: Literal[WALLS] | None = None  # type: ignore[valid-type]
    product_id: str | None = Field(default=None, pattern=r"^p_\d{4}$")


class ProposeIn(_In):
    changes: list[ChangeIn] = Field(min_length=1, max_length=MAX_CHANGES)


class AnswerPendingIn(_In):
    accept: bool


# ------------------------------------------------------------------------- tool definitions


def _nullable(t: dict) -> dict:
    return {"anyOf": [t, {"type": "null"}]}


def _enum(values: list[str]) -> dict:
    return {"type": "string", "enum": values}


def _obj(props: dict, description: str | None = None) -> dict:
    out = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    if description:
        out["description"] = description
    return out


TOOLS: list[dict] = [
    {
        "name": "get_room",
        "description": ("The room as it is now: size, doors and windows, every piece with its product id, size, "
                        "price and position, which design rules pass, the narrowest walkway, the intake answers "
                        "and whether a change is waiting for the user's answer. Call it before answering a "
                        "question about the room."),
        "strict": True,
        "input_schema": _obj({}),
    },
    {
        "name": "search_catalog",
        "description": ("Real products from the store catalog for one category, for this room type, cheapest "
                        "first after the room's style. Use it to answer what is available, or to find a product "
                        "the user can choose; then propose_changes with kind 'swap' and its product_id."),
        "strict": True,
        "input_schema": _obj({
            "category": _enum(CATEGORIES),
            "max_price_sar": _nullable({"type": "number"}),
            "min_price_sar": _nullable({"type": "number"}),
            "max_width_cm": _nullable({"type": "number"}),
            "max_depth_cm": _nullable({"type": "number"}),
            "style": _nullable(_enum(STYLES)),
        }),
    },
    {
        "name": "save_answers",
        "description": ("Record intake answers the user just gave in words: who uses the room, the budget in SAR, "
                        "what matters most. Only what the user actually said; leave the rest empty or null."),
        "strict": True,
        "input_schema": _obj({
            "who": {"type": "array", "items": _enum(WHO)},
            "budget_sar": _nullable({"type": "number"}),
            "priorities": {"type": "array", "items": _enum(PRIORITIES)},
        }),
    },
    {
        "name": "propose_changes",
        "description": (
            "Prepare up to 3 changes to the design, solved together by the Solver. Nothing changes until the user "
            "says yes. Kinds: move (category + wall: north, south, east, west, window, door), remove (category), "
            "add (category), cheaper / bigger / smaller (category, or null for cheaper = the priciest piece), "
            "swap (category + product_id from search_catalog), cozy (warmer feel), space (wider walkway). "
            "The result says whether every rule passes and what it costs or saves."),
        "strict": True,
        "input_schema": _obj({
            "changes": {"type": "array", "items": _obj({
                "kind": _enum(list(KINDS)),
                "category": _nullable(_enum(CATEGORIES)),
                "wall": _nullable(_enum(list(WALLS))),
                "product_id": _nullable({"type": "string"}),
            })},
        }),
    },
    {
        "name": "answer_pending",
        "description": ("Pass on the user's answer to the change that is waiting. Only when the user's latest "
                        "message clearly says yes (accept) or no (reject) to it, never on your own."),
        "strict": True,
        "input_schema": _obj({"accept": {"type": "boolean"}}),
    },
]
TOOL_NAMES = [t["name"] for t in TOOLS]


# ------------------------------------------------------------------------- what the tools do


def room_facts(room: Room, pending: list[ProposedChange] | None = None) -> dict:
    """Everything the agent may know about the room, from the Room state only."""
    r = room.room
    walk = None
    if room.items and all(i.is_placed for i in room.items):
        walk = next((o.measured_cm for o in check(room.model_dump(by_alias=True))
                     if o.id == "walkway_min_60" and o.measured_cm is not None), None)
    return {
        "room": {"type": r.type, "width_cm": r.width_cm, "length_cm": r.length_cm,
                 "walls": "north/south walls run along the width, east/west along the length"},
        "openings": [{"kind": o.kind, "wall": o.wall, "width_cm": o.width_cm} for o in room.openings],
        "pieces": [{"product_id": i.product_id, "category": i.category, "w_cm": i.w_cm, "d_cm": i.d_cm,
                    "price_sar": i.price_sar, "x_cm": i.x_cm, "y_cm": i.y_cm, "rotation_deg": i.rotation_deg}
                   for i in room.items],
        "total_sar": round(sum(i.price_sar for i in room.items), 2),
        "rules": None if room.checks is None else
        {"all_pass": room.checks.all_rules_pass, "failed": room.checks.failed},
        "narrowest_walkway_cm": walk,
        "intake": None if room.intake is None else {
            "users": room.intake.users, "budget_sar": room.intake.budget_sar,
            "priorities": room.intake.priorities, "own_pieces_never_change": room.intake.keep_items,
            "not_answered": missing(room.intake)},
        "change_waiting_for_answer": [c.model_dump(exclude_none=True) for c in pending] if pending else None,
    }


def _get_room(t: Turn, _: GetRoomIn) -> dict:
    return room_facts(t.room, t.pending)


def _search(t: Turn, a: SearchIn) -> dict:
    """TEMPORARY stand-in for Person 3's product matching (backend/tools/matching.py, still a
    stub in main): a plain catalog filter, ordered by the room's style then price. When their
    ranked shortlist exists, return it here instead; the tool's name and input stay the same,
    so the agent and its prompt do not change."""
    dna = t.room.style_dna
    liked = set(a.style and [a.style] or (sorted(dna.styles, key=lambda s: -dna.styles[s])[:2] if dna else []))
    rows = [p for p in t.products() if p["category"] == a.category and p["room_type"] in (t.room.room.type, "both")
            and (a.max_price_sar is None or p["price_sar"] <= a.max_price_sar)
            and (a.min_price_sar is None or p["price_sar"] >= a.min_price_sar)
            and (a.max_width_cm is None or p["w_cm"] <= a.max_width_cm)
            and (a.max_depth_cm is None or p["d_cm"] <= a.max_depth_cm)
            and (a.style is None or a.style in p["style_tags"])]
    rows.sort(key=lambda p: (-len(liked & set(p["style_tags"])), p["price_sar"]))
    return {"found": len(rows), "products": [
        {"product_id": p["product_id"], "name": p["name"], "w_cm": p["w_cm"], "d_cm": p["d_cm"],
         "h_cm": p["h_cm"], "price_sar": p["price_sar"], "style_tags": p["style_tags"]}
        for p in rows[:SEARCH_LIMIT]]}


def _save_answers(t: Turn, a: SaveAnswersIn) -> dict:
    answers = IntakeAnswers(who=list(a.who), budget=a.budget_sar, priorities=list(a.priorities))
    t.intake = to_intake(answers, t.intake or t.room.intake)
    return {"saved": True, "users": t.intake.users, "budget_sar": t.intake.budget_sar,
            "priorities": t.intake.priorities, "still_not_answered": missing(t.intake)}


def _propose(t: Turn, a: ProposeIn) -> dict:
    """Changes are solved one after another on the proposed room, so they add up."""
    room, changes, replies = t.room, [], []
    for c in a.changes:
        p = propose_request(room, EditRequest(c.kind, c.category, c.wall, c.product_id), t.products())
        replies.append(p.reply)
        if p.room is None:  # this one cannot be done: nothing from this call is proposed
            t.proposal = None
            return {"proposed": False, "results": replies,
                    "note": "Nothing is waiting for the user: this change cannot be done as asked."}
        room, changes = p.room, changes + p.changes
    t.proposal = Proposal(a.changes[-1].kind, " ".join(replies), changes, room, room.checks.all_rules_pass)
    added = sum(i.price_sar for i in room.items) - sum(i.price_sar for i in t.room.items)
    return {"proposed": True, "waiting_for_user_yes": True, "results": replies,
            "all_rules_pass": room.checks.all_rules_pass, "failed_rules": room.checks.failed,
            "total_before_sar": round(sum(i.price_sar for i in t.room.items), 2),
            "total_after_sar": round(sum(i.price_sar for i in room.items), 2), "difference_sar": round(added, 2),
            # the same as plain amounts, the way a reply says them ("saves 885 SAR")
            "saves_sar": round(max(0.0, -added), 2), "costs_more_sar": round(max(0.0, added), 2)}


def _answer_pending(t: Turn, a: AnswerPendingIn) -> dict:
    if not t.pending and t.proposal is None:
        return {"error": "No change is waiting for an answer."}
    t.decision = a.accept
    return {"recorded": "accepted: it will be applied now" if a.accept else "rejected: nothing changes"}


_RUN = {"get_room": (GetRoomIn, _get_room), "search_catalog": (SearchIn, _search),
        "save_answers": (SaveAnswersIn, _save_answers), "propose_changes": (ProposeIn, _propose),
        "answer_pending": (AnswerPendingIn, _answer_pending)}


def run_tool(t: Turn, name: str, args: Any) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON text for the model, is_error)."""
    t.calls.append(name)
    if name not in _RUN:
        return json.dumps({"error": f"unknown tool {name!r}"}), True
    model, fn = _RUN[name]
    try:
        out = fn(t, model.model_validate(args or {}))
    except ValidationError as e:
        return json.dumps({"error": "invalid input", "details": e.errors(include_url=False)}, default=str), True
    t.outputs.append(out)
    return json.dumps(out, ensure_ascii=False, default=str), "error" in out
