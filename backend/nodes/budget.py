"""
budget.py

Owner: Shaden (Products)
Purpose: Budget node: totals the chosen items from the catalog, compares with the user's
budget and suggests cheaper same-style swaps. Runs after the Solver has placed the items.
Reads (Room state): items, intake.budget_sar, intake.keep_items
Writes (Room state): budget (total, limit, suggestions)

- No LLM: every number comes from backend/tools/budget.py, which reads the catalog.
- Suggestions are only suggestions. Nothing is swapped here; the user applies one on the
  shopping screen (POST /rooms/{id}/shopping/swap).
- Bigger alternatives need the Solver (seconds per call), so they are only checked when the
  room is over budget. Within budget, only same-size-or-smaller alternatives are offered.
- If an item does not match the catalog (missing product, changed price), the node says so
  and leaves budget as it was, instead of stopping the whole design.
"""

from __future__ import annotations

import logging

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.state import GraphState, node_update
from backend.tools.budget import PriceMismatchError, budget_report
from backend.tools.catalog import CatalogError

NODE = "budget"
LABEL = "Budget"
MAX_SUGGESTIONS = 3

log = logging.getLogger(__name__)


def fit(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


def _sar(x: float) -> str:
    return f"{x:,.0f} SAR"


def budget(state: GraphState) -> dict:
    """Reads: items, intake (budget_sar, keep_items). Writes: budget."""
    room = state["room"]
    if not room.items:
        return node_update(NODE, room, events=[step(NODE, LABEL, "No pieces picked yet, nothing to price.")])

    limit = room.intake.budget_sar if room.intake else None
    try:
        report = budget_report(room, max_suggestions=MAX_SUGGESTIONS, check_fit=False)
        if limit is not None and report.total_sar > limit:
            # Over budget: also look at bigger alternatives, checked by the Solver.
            report = budget_report(room, max_suggestions=MAX_SUGGESTIONS, check_fit=True)
    except (PriceMismatchError, KeyError, CatalogError) as e:
        log.warning("budget skipped: %s", e)
        text = "Could not check prices: a chosen piece does not match the catalog."
        return node_update(NODE, room, events=[step(NODE, LABEL, text)])

    events = []
    if report.limit_sar is None:
        events.append(step(NODE, LABEL, fit(f"Total {_sar(report.total_sar)}. No budget set yet.")))
    elif report.within_budget:
        left = report.limit_sar - report.total_sar
        events.append(step(NODE, LABEL, fit(
            f"Total {_sar(report.total_sar)} of {_sar(report.limit_sar)}: {_sar(left)} left.")))
    else:
        events.append(step(NODE, LABEL, fit(
            f"Total {_sar(report.total_sar)}: {_sar(report.over_by_sar)} over your "
            f"{_sar(report.limit_sar)} budget.")))

    if report.suggestions:
        saving = report.total_sar - report.total_if_all_applied_sar
        n = len(report.suggestions)
        events.append(step(NODE, LABEL, fit(
            f"Found {n} cheaper same-style swap{'s' if n > 1 else ''}, saving up to {_sar(saving)}.")))
    elif report.limit_sar is not None and not report.within_budget:
        events.append(step(NODE, LABEL, "No cheaper same-style swaps in the catalog for these pieces."))

    new_budget = report.to_budget()
    if new_budget == room.budget:
        return node_update(NODE, room, events=events)
    return node_update(NODE, room, events=events, budget=new_budget)
