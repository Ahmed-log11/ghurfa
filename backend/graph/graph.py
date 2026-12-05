"""
graph.py

Owner: Ahmed
Purpose: The LangGraph graph: node order, the Solver -> Stylist retry loop, error paths,
and run_design(), which streams LiveEvents for the /design SSE route.

Flow (intake comes before taste):

    room_scout -> coordinator (intake) -> taste -> stylist -> solver -> budget -> render -> END
                                                      ^           |
                                                      +-----------+  layout does not fit (max 3 tries)

- Nodes are plugged in BY NAME (NODE_ORDER). Pass your own mapping to build_graph() /
  run_design() (tests use placeholders); otherwise load_nodes() imports the real ones
  from NODE_PATHS.
- "Does not fit" = after the Solver, room.checks is None or checks.all_rules_pass is False.
  The graph goes back to the Stylist (which reads checks) until the Solver has tried
  MAX_FIT_TRIES times. After that the Coordinator says so and the flow goes on with
  the best layout; the final done event carries all_rules_pass=False.
- A node that raises, returns a bad update, or writes a field it does not own never
  crashes the run: the graph emits a clear failed step event for that node, stops, and
  run_design() still ends with a done event (all_rules_pass=False).
"""

from __future__ import annotations

import functools
import importlib
import logging
import operator
import os
from pathlib import Path
from collections.abc import Callable, Iterator, Mapping
from typing import Annotated, Any

from langgraph.graph import END, START, StateGraph

from backend.graph.events import LiveEvent, StepEvent, done, step
from backend.graph.state import FIELD_OWNERS, GraphState, OwnershipError, initial_state
from backend.schemas.room import Room

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. Order, labels, limits
# ---------------------------------------------------------------------------

NODE_ORDER: tuple[str, ...] = (
    "room_scout", "coordinator", "taste", "stylist", "solver", "budget", "render",
)

# Names the user sees on screen 5 (used for the graph's own failed-step events).
LABELS: dict[str, str] = {
    "room_scout": "Room scout",
    "coordinator": "Coordinator",
    "taste": "Taste",
    "stylist": "Stylist",
    "solver": "Solver",
    "budget": "Budget",
    "render": "Render",
}

MAX_FIT_TRIES = 3            # docs/API.md: every loop stops after 3 tries
FIT_LIMIT = "fit_limit"      # graph-internal node, speaks as the Coordinator
RECURSION_LIMIT = 50         # 7 nodes + 3 stylist/solver rounds stays well under this

# Where the real nodes will live: "module:function". Teammates fill these in;
# a missing one becomes a failed step at run time, not an import crash.
NODE_PATHS: dict[str, str] = {
    "room_scout": "backend.nodes.room_scout:room_scout",
    "coordinator": "backend.nodes.coordinator:coordinator",
    "taste": "backend.nodes.taste:taste",
    "stylist": "backend.nodes.stylist:stylist",
    "solver": "backend.nodes.solver:solver",
    "budget": "backend.nodes.budget:budget",
    "render": "backend.nodes.render:render",
}

NodeFn = Callable[[GraphState], dict]


class RunState(GraphState):
    """GraphState plus the graph's own bookkeeping. Nodes never write these keys."""

    solver_runs: Annotated[int, operator.add]  # +1 per Solver run
    failed: str | None                         # id of the node that failed, if any


# ---------------------------------------------------------------------------
# 2. Loading nodes by name
# ---------------------------------------------------------------------------


class NodeNotReady(NotImplementedError):
    """The node's module or function does not exist yet: skipped, not a failure."""


def _not_ready(name: str, reason: str) -> NodeFn:
    def node(state: GraphState) -> dict:
        raise NodeNotReady(f"{name} is not available: {reason}")

    return node


def load_nodes(paths: Mapping[str, str] = NODE_PATHS) -> dict[str, NodeFn]:
    """Import the real nodes. Anything missing becomes a node that fails cleanly."""
    nodes: dict[str, NodeFn] = {}
    for name in NODE_ORDER:
        try:
            module, func = paths[name].split(":")
            nodes[name] = getattr(importlib.import_module(module), func)
        except Exception as exc:  # missing file, missing function, typo in the path
            nodes[name] = _not_ready(name, repr(exc))
    llm = stylist_llm()
    if llm is not None and name_is_real(nodes.get("stylist")):
        nodes["stylist"] = functools.partial(nodes["stylist"], llm=llm)
    return nodes


def name_is_real(fn: NodeFn | None) -> bool:
    return fn is not None and getattr(fn, "__name__", "") != "node"  # _not_ready() returns `node`


ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def stylist_llm():
    """The Stylist's LLM for real design runs: Shaden's Claude agent when ANTHROPIC_API_KEY is set
    (in the environment or the project's .env), else None, so the Stylist uses its code picker.
    Never raises: a missing package or a bad setup also means None."""
    try:
        from dotenv import load_dotenv

        load_dotenv(ENV_FILE, override=False)  # a real environment variable (Docker) wins
    except ImportError:
        pass
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        from backend.nodes.stylist_agent import ClaudeAgent

        return ClaudeAgent()
    except Exception:
        log.exception("Stylist agent could not start; using the code picker")
        return None


# ---------------------------------------------------------------------------
# 3. Guard: wraps every node so errors become events, not crashes
# ---------------------------------------------------------------------------


def _failed(name: str) -> dict[str, Any]:
    text = f"{LABELS[name]} could not finish this step, so the design stopped here."
    return {"events": [step(name, LABELS[name], text)], "failed": name}


def _check_update(name: str, before: Room, out: Any) -> None:
    """The node's return value must look like node_update(...) and respect FIELD_OWNERS."""
    if not isinstance(out, dict) or not isinstance(out.get("room"), Room):
        raise TypeError(f"{name} must return node_update(...)")
    events = out.get("events")
    if not events or not all(isinstance(e, StepEvent) and e.node == name for e in events):
        raise ValueError(f"{name} must return at least one step event of its own")
    after: Room = out["room"]
    changed = {f for f in Room.model_fields if getattr(before, f) != getattr(after, f)}
    not_owned = changed - FIELD_OWNERS[name]
    if not_owned:
        raise OwnershipError(f"{name} changed fields it does not own: {sorted(not_owned)}")


def _guarded(name: str, fn: NodeFn) -> Callable[[RunState], dict]:
    def run(state: RunState) -> dict:
        before = state["room"]
        try:
            out = fn(state)
            _check_update(name, before, out)
        except NodeNotReady as exc:
            # Not built yet (a teammate's node in progress): say so and carry on.
            log.warning("%s", exc)
            return {"events": [step(name, LABELS[name], f"{LABELS[name]} is not ready yet, skipped.")]}
        except Exception:
            log.exception("node %s failed", name)
            return _failed(name)
        update: dict[str, Any] = {"room": out["room"], "events": list(out["events"])}
        # Graph-state channels from state.py: Solver -> Stylist requests, questions for the user.
        for key in ("fit_requests", "questions"):
            if key in out:
                update[key] = out[key]
        if name == "solver":
            update["solver_runs"] = 1
        return update

    return run


def _fit_limit(state: RunState) -> dict:
    text = f"No layout passed every rule after {MAX_FIT_TRIES} tries. Showing the closest one; you can edit it."
    return {"events": [step("coordinator", LABELS["coordinator"], text)]}


# ---------------------------------------------------------------------------
# 4. Routing
# ---------------------------------------------------------------------------


def _then(target: str) -> Callable[[RunState], str]:
    def route(state: RunState) -> str:
        return END if state.get("failed") else target

    return route


def _layout_fits(room: Room) -> bool:
    return room.checks is not None and room.checks.all_rules_pass


def _after_solver(state: RunState) -> str:
    if state.get("failed"):
        return END
    if _layout_fits(state["room"]):
        return "budget"
    if state.get("solver_runs", 0) >= MAX_FIT_TRIES:
        return FIT_LIMIT
    return "stylist"


# ---------------------------------------------------------------------------
# 5. Build
# ---------------------------------------------------------------------------


def build_graph(nodes: Mapping[str, NodeFn]):
    """Compile the graph from a {node name: function} mapping with exactly NODE_ORDER's names."""
    missing = set(NODE_ORDER) - set(nodes)
    extra = set(nodes) - set(NODE_ORDER)
    if missing or extra:
        raise ValueError(f"nodes must match NODE_ORDER; missing {sorted(missing)}, unknown {sorted(extra)}")

    g = StateGraph(RunState)
    for name in NODE_ORDER:
        g.add_node(name, _guarded(name, nodes[name]))
    g.add_node(FIT_LIMIT, _fit_limit)

    g.add_edge(START, NODE_ORDER[0])
    for here, nxt in zip(NODE_ORDER, NODE_ORDER[1:]):
        if here == "solver":
            g.add_conditional_edges("solver", _after_solver, ["budget", "stylist", FIT_LIMIT, END])
        else:
            g.add_conditional_edges(here, _then(nxt), [nxt, END])
    g.add_edge(FIT_LIMIT, "budget")
    g.add_edge(NODE_ORDER[-1], END)
    return g.compile()


# ---------------------------------------------------------------------------
# 6. Run: what the /design SSE route calls
# ---------------------------------------------------------------------------


def run_design(room: Room, nodes: Mapping[str, NodeFn] | None = None) -> Iterator[LiveEvent]:
    """Run the graph on a Room and yield LiveEvents in order, ending with one DoneEvent.

    For the route:  for ev in run_design(room): yield ev.to_sse()
    Never raises: anything unexpected becomes a failed step + done(all_rules_pass=False).
    """
    final_room, failed = room, None
    try:
        app = build_graph(nodes if nodes is not None else load_nodes())
        start: RunState = {**initial_state(room), "solver_runs": 0, "failed": None}
        for update in app.stream(start, stream_mode="updates", config={"recursion_limit": RECURSION_LIMIT}):
            for out in update.values():
                if not out:
                    continue
                yield from out.get("events", [])
                final_room = out.get("room", final_room)
                failed = failed or out.get("failed")
    except Exception:
        log.exception("design run failed for room %s", room.id)
        failed = failed or "coordinator"
        yield step("coordinator", LABELS["coordinator"], "Something went wrong, so the design stopped here.")
    yield done(room.id, all_rules_pass=failed is None and _layout_fits(final_room))

