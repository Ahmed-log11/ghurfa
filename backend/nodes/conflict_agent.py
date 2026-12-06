"""
conflict_agent.py

Owner: Person 4 (Space)
Purpose: The Coordinator as an agent on screen 5 (POST /rooms/{id}/design): when the Solver says some
pieces do not fit, Claude looks at the whole room and the user's priorities and decides what the
Stylist should look again for, then tells the user why. Called by the Solver node
(backend/nodes/solver.py); its lines carry the label "Coordinator".
Reads (Room state): room, intake, items, checks
Writes (Room state): nothing. The plan goes back to the Solver node: fit requests for the Stylist
(the Solver's own FitRequest format, so the Stylist reads them as before) and lines for screen 5.

One conflict:
1. The facts (room, priorities, pieces, what does not fit and the free space the Solver found) go
   in the user turn; the system prompt and tools stay the same bytes and are cached.
2. Claude may check the catalog and run up to 3 what-ifs with the Solver (without a piece, or with
   a smaller real product), then calls decide.
3. Guardrail: every size and price in the lines must come from the facts, the catalog or a tool
   result. Otherwise decide fails with the numbers that are wrong and Claude writes again
   (MAX_TRIES); after that the rules' plan is used.

Without Claude (no ANTHROPIC_API_KEY, the anthropic package missing, any API error, or no decision)
the rules decide, exactly as before: every Solver request goes to the Stylist, and
coordinator.conflict_lines() says what does not fit.
"""

from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from typing import Any

from backend.graph import guardrails as g
from backend.graph.guardrails import check_numbers, find_numbers
from backend.graph.prompts import load_prompt
from backend.nodes.coordinator import conflict_lines, fit
from backend.nodes.coordinator_agent import BETAS, MAX_TOKENS, MODEL, _strings
from backend.schemas.room import Room
from backend.tools import conflict_tools as ft
from backend.tools.conflict_tools import ConflictTurn, Plan

log = logging.getLogger(__name__)

PROMPT = "coordinator_conflicts"
EFFORT = os.environ.get("COORDINATOR_CONFLICT_EFFORT", "low")   # screen 5 waits for it: keep it quick
MAX_ROUNDS = 6      # tool rounds for one conflict
MAX_TRIES = 3       # decide calls with an unknown number before the rules take over


def with_rules(room: Room, fit_requests: list, catalog: list[dict] | None = None) -> Plan:
    """The plan without Claude: ask the Stylist for every piece the Solver could not place."""
    return Plan([r.as_dict() for r in fit_requests], conflict_lines(room, fit_requests, catalog))


@lru_cache
def _numbers_catalog() -> g.Catalog:
    return g.load_catalog()


class ConflictAgent:
    """Claude with the conflict tools. No memory: each Solver result is a new question."""

    def __init__(self, client: Any = None, model: str = MODEL, effort: str = EFFORT):
        if client is None:
            import anthropic  # only needed when Claude is really used

            client = anthropic.Anthropic(max_retries=2, timeout=60)
        self.client, self.model, self.effort = client, model, effort
        self.system = load_prompt(PROMPT)

    def _create(self, messages: list[dict]):
        return self.client.beta.messages.create(
            model=self.model, max_tokens=MAX_TOKENS, system=self.system, tools=ft.TOOLS, messages=messages,
            output_config={"effort": self.effort}, cache_control={"type": "ephemeral"},
            betas=BETAS, fallbacks="default")

    def resolve(self, t: ConflictTurn) -> Plan | None:
        """Claude's plan, or None when it did not reach a valid one (the rules are used then)."""
        facts = ft.conflict_facts(t)
        messages: list[dict] = [{"role": "user", "content": [
            {"type": "text", "text": f"<conflict_facts>\n{json.dumps(facts, ensure_ascii=False)}\n</conflict_facts>"}]}]
        tries = 0
        for _ in range(MAX_ROUNDS + MAX_TRIES):
            resp = self._create(messages)
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "pause_turn":
                continue
            if resp.stop_reason != "tool_use":
                return None  # refusal, or text without a decision
            results = []
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                text, err = ft.run_tool(t, b.name, b.input)
                if b.name == "decide" and not err:
                    check = check_numbers(" ".join(t.plan.lines), self._allowed(t, facts))
                    if not check.ok:
                        tries += 1
                        log.info("room %s: conflict lines have numbers from nowhere: %s",
                                 t.room.id, [m.text for m in check.unknown])
                        t.plan, text, err = None, json.dumps({"error": check.feedback()}), True
                        if tries >= MAX_TRIES:
                            return None
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": text,
                                **({"is_error": True} if err else {})})
            if t.plan is not None:
                return Plan(t.plan.requests, [fit(s) for s in t.plan.lines], used_llm=True, tools=t.calls)
            messages.append({"role": "user", "content": results})
        return None

    @staticmethod
    def _allowed(t: ConflictTurn, facts: dict) -> g.AllowedNumbers:
        allowed = g.allowed_numbers(t.room, _numbers_catalog(), *t.outputs)
        found = [m for text in _strings(facts) + _strings(t.outputs) for m in find_numbers(text)]
        sizes = [v for d in facts["does_not_fit"] for k in ("current_w_cm", "current_d_cm", "max_w_cm", "max_d_cm")
                 if (v := d[k]) is not None]
        sizes += [s[k] for d in facts["does_not_fit"] for s in d["free_space_now"] + d["free_space_if_others_move"]
                  for k in ("w_cm", "d_cm")]
        sizes += [facts["room"]["width_cm"], facts["room"]["length_cm"]]
        return allowed.plus({"quoted_sar": [m.value for m in found if m.kind == "price"],
                             "quoted_cm": [m.value for m in found if m.kind == "size"] + sizes})


# ------------------------------------------------------------------------- entry points


_agent: ConflictAgent | None = None


def get_llm() -> ConflictAgent | None:
    """The Claude agent, or None when it is not set up (the rules are used instead)."""
    global _agent
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    if _agent is None:
        try:
            _agent = ConflictAgent()
        except ImportError:
            return None
    return _agent


def resolve_conflicts(room: Room, solved: dict, fit_requests: list, llm: ConflictAgent | None = None,
                      catalog: list[dict] | None = None) -> Plan:
    """The Solver's "does not fit" result -> fit requests for the Stylist and lines for screen 5."""
    if not fit_requests:
        return Plan([], [])
    if llm is None:
        return with_rules(room, fit_requests, catalog)
    t = ConflictTurn(room, solved, fit_requests, catalog)
    try:
        plan = llm.resolve(t)
    except Exception as exc:  # the API is down, the key is wrong...: the rules still decide
        if getattr(exc, "status_code", None):
            log.warning("room %s: Claude said %s, the rules resolve the conflict: %s", room.id, exc.status_code, exc)
        else:
            log.exception("room %s: the conflict agent failed, using the rules", room.id)
        plan = None
    return plan or with_rules(room, fit_requests, catalog)
