"""
solver.py

Owner: Person 4 (Space)
Purpose: Solver node: places every selected item in the room (centimetres) and checks
every hard design rule. When something does not fit it says what would fit instead.
Reads (Room state): room, openings, intake.keep_items, items
Writes (Room state): items (x_cm, y_cm, rotation_deg only), checks
Writes (graph state): fit_requests, the pieces that do not fit (FitRequest.as_dict()), for the
Stylist; [] when everything fits. Only when the graph state has that key (backend/graph/state.py).

The work is done by backend/tools/solver (placement search + design rules). This node only
turns the GraphState into a solver call, keeps the best of MAX_RETRIES runs, and tells
screen 5 what happened. No LLM: positions and rule results come only from the solver.
Product sizes are never changed here; a piece that does not fit is reported, and the
Coordinator asks the Stylist for a smaller one: those lines come from
coordinator.conflict_lines() and carry the label "Coordinator" (docs/API.md section 3).
When the graph comes back with the same pieces (the Stylist found nothing smaller, or picked
the same pieces again), the layout is not searched again: the result of the earlier try in
this design run is reused (a solve is deterministic), the Coordinator says once that the
closest layout is kept, and the same requests go back to the Stylist instead of a repeated
"does not fit" line. This saves a full search (about half a minute in a tight room) per try.
"""

from __future__ import annotations

import threading
from collections import OrderedDict

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.state import GraphState, node_update
from backend.nodes.coordinator import LABEL as COORDINATOR, conflict_lines
from backend.tools.solver.placement import solve

NODE = "solver"
LABEL = "Arranging your room"
MAX_RETRIES = 3  # docs/API.md: every loop stops after 3 tries; each try is a new search seed
CACHE_SIZE = 64  # earlier results kept for the "same pieces again" case
KEPT = ("No smaller piece was found for this space, so I kept the closest layout. "
        "You can change it in the chat.")
SAME = "Same pieces as the last try: nothing new to place."

_cache: OrderedDict[tuple, dict] = OrderedDict()
_lock = threading.Lock()


def fit(text: str) -> str:
    """Step text is at most 140 characters."""
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


def _best_layout(room: dict) -> dict:
    """Solve with up to MAX_RETRIES seeds; stop at the first layout where every rule passes,
    otherwise keep the one with the fewest failed rules."""
    best = None
    for seed in range(MAX_RETRIES):
        res = solve(room, seed=seed)
        failed = res["room"]["checks"]["failed"]
        if best is None or len(failed) < len(best["room"]["checks"]["failed"]):
            best = res
        if not failed:
            break
    return best


def _summary(room, res: dict) -> list[tuple[str, str]]:
    """(label, text) for screen 5: the Solver's line, then the Coordinator's request to the
    Stylist for each piece that does not fit (at most 3)."""
    checks = res["room"]["checks"]
    if checks["all_rules_pass"]:
        n = len(checks["rules"])
        return [(LABEL, f"Everything fits: all {n} design rules pass.")]
    lines = [(LABEL, f"Some pieces do not fit yet ({len(checks['failed'])} rules fail).")]
    lines += [(COORDINATOR, t) for t in conflict_lines(room, res["fit_requests"][:MAX_RETRIES])]
    if len(lines) == 1:
        lines.append((LABEL, "Failed: " + ", ".join(checks["failed"])))
    return lines


def _key(room) -> tuple:
    """Everything a solve depends on: the room, its openings, the user's own pieces and their
    positions, and the pieces picked (in order, with their sizes)."""
    keep = tuple((room.intake.keep_items if room.intake else None) or [])
    owned = set(keep)
    return (room.id, room.room.width_cm, room.room.length_cm,
            tuple((o.kind, o.wall, o.offset_cm, o.width_cm) for o in room.openings), keep,
            tuple((i.product_id, i.category, i.w_cm, i.d_cm,
                   (i.x_cm, i.y_cm, i.rotation_deg) if i.product_id in owned else None) for i in room.items))


def _tried_before(state: GraphState) -> bool:
    """The Solver already ran in this design run (its events are in the state)."""
    return any(getattr(e, "node", None) == NODE for e in state.get("events") or [])


def _again(state: GraphState, cached: dict) -> list[tuple[str, str]]:
    """What to say when the same pieces come back: once that the closest layout is kept."""
    said = {getattr(e, "text", "") for e in state.get("events") or []}
    if cached["checks"]["all_rules_pass"]:
        return [(LABEL, f"Everything fits: all {len(cached['checks']['rules'])} design rules pass.")]
    return [(LABEL, SAME)] if fit(KEPT) in said else [(COORDINATOR, KEPT)]


def solver(state: GraphState) -> dict:
    """GraphState in, partial update out: new item positions and the rule checks."""
    room = state["room"]
    if not room.items:
        out = node_update(NODE, room, events=[step(NODE, LABEL, "No furniture picked yet, nothing to place.")])
        return _with_fit_requests(state, out, [])

    key = _key(room)
    with _lock:
        cached = _cache.get(key) if _tried_before(state) else None
    if cached is not None:  # the same pieces as an earlier try in this run: same layout, said once
        events = [step(NODE, label, fit(t)) for label, t in _again(state, cached)]
        out = node_update(NODE, room, events=events, items=cached["items"], checks=cached["checks"])
        return _with_fit_requests(state, out, list(cached["requests"]))

    res = _best_layout(room.model_dump(by_alias=True))
    placed = res["room"]
    requests = [r.as_dict() for r in res["fit_requests"]]
    with _lock:
        _cache[key] = {"items": placed["items"], "checks": placed["checks"], "requests": requests}
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    events = [step(NODE, label, fit(t)) for label, t in _summary(room, res)]
    out = node_update(NODE, room, events=events, items=placed["items"], checks=placed["checks"])
    return _with_fit_requests(state, out, requests)


def _with_fit_requests(state: GraphState, out: dict, requests: list[dict]) -> dict:
    """Hand the pieces that do not fit to the Stylist, if the graph state carries fit_requests."""
    return {**out, "fit_requests": requests} if "fit_requests" in state else out
