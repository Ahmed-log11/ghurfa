"""
budget.py

Owner: Shaden (Products)  [node added by Ahmed during integration; Shaden to review]
Purpose: Budget node: wraps the Budget tool (backend/tools/budget.py) so the graph can run it.
Reads (Room state): items, intake.budget_sar. Writes (Room state): budget.

No LLM here: totals and swaps come from the catalog through budget_report().
"""

from __future__ import annotations

from backend.graph.events import step
from backend.graph.state import GraphState, node_update
from backend.tools.budget import budget_report

NODE = "budget"
LABEL = "Budget"


def budget(state: GraphState) -> dict:
    room = state["room"]
    if not room.items:
        return node_update(NODE, room, events=[step(NODE, LABEL, "No pieces picked yet, nothing to price.")])

    report = budget_report(room)
    new_budget = report.to_budget()
    if new_budget is None:
        text = f"Total {report.total_sar:,.0f} SAR. No budget given, so no limit to check."
        return node_update(NODE, room, events=[step(NODE, LABEL, text)])

    if report.within_budget:
        text = f"Total {report.total_sar:,.0f} of {report.limit_sar:,.0f} SAR: within budget."
    else:
        text = f"Total {report.total_sar:,.0f} SAR, {report.over_by_sar:,.0f} over the budget."
    if report.suggestions:
        text += f" {len(report.suggestions)} cheaper swap(s) ready."
    return node_update(NODE, room, events=[step(NODE, LABEL, text[:140])], budget=new_budget)
