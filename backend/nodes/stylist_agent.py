"""
stylist_agent.py

Owner: Shaden (Products)
Purpose: The Stylist's LLM loop: the model calls tools, every submit_selection goes through the
code guardrail (check_selection), and the loop stops after MAX_TURNS / MAX_RETRIES.

Two ways to run the same loop:
- ClaudeAgent: the official Anthropic SDK (production). Model from GHURFA_LLM_MODEL, default
  Claude Sonnet 5.5; the API key from ANTHROPIC_API_KEY (read from .env at the repo root).
- run_agent(room, llm): any LangChain chat model with bind_tools (tests use a scripted fake).
Both share ToolExecutor, so the guardrail and limits are identical.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from pydantic import BaseModel, ValidationError

from backend.graph.prompts import as_data, load_prompt
from backend.schemas.room import Room
from backend.tools.matching import room_context
from backend.tools.registry import ToolInputError, registry
from backend.tools.selection import Pick, SubmitSelectionIn, check_selection, room_plan

NODE = "stylist"
MAX_RETRIES = 3     # rejected submissions before the fallback (docs/API.md: loops stop after 3)
MAX_TURNS = 12      # model calls per run
AGENT_TOOLS = ["get_room_plan", "match_products", "get_product", "score_room_set", "submit_selection"]
NUDGE = "Use the tools, then call submit_selection with the full selection."

DEFAULT_MODEL = "claude-sonnet-5-5"
MODEL_ENV = "GHURFA_LLM_MODEL"
REPO_ROOT = Path(__file__).resolve().parents[2]

log = logging.getLogger(__name__)


class AgentResult(BaseModel):
    picks: list[Pick] | None      # None: the agent did not produce an accepted selection
    turns: int
    rejected: int                 # submissions that failed the guardrail
    why: str = ""                 # short reason when picks is None
    input_tokens: int = 0         # Claude only: for cost tracking
    output_tokens: int = 0
    cache_read_tokens: int = 0


def room_brief(room: Room) -> str:
    """Facts for the LLM, all from the Room state and tools. User free text is passed separately."""
    plan = room_plan(room)
    dna = room.style_dna
    facts = {
        "room": {"type": room.room.type, "width_cm": room.room.width_cm, "length_cm": room.room.length_cm},
        "plan": plan.model_dump(),
        "style_dna": None if dna is None else {
            "styles": dna.styles, "materials": dna.materials, "palette": dna.palette,
            "warmth": dna.warmth, "density": dna.density},
        "users": room.intake.users if room.intake else None,
        "priorities": room.intake.priorities if room.intake else [],
    }
    return "Room facts (from the system, trusted):\n" + json.dumps(facts, ensure_ascii=False, sort_keys=True)


def user_notes(room: Room) -> str | None:
    if room.intake and room.intake.notes:
        return "User notes:\n" + as_data(room.intake.notes)
    return None


class ToolExecutor:
    """Runs one tool call. submit_selection is checked here, so accepted picks are exactly these."""

    def __init__(self, room: Room) -> None:
        self.room = room
        self.rejected = 0
        self.accepted: list[Pick] | None = None

    def __call__(self, name: str, args: dict) -> tuple[str, bool]:
        """Returns (content for the model, is_error)."""
        if name not in AGENT_TOOLS:
            return f"unknown tool {name!r}; use one of {AGENT_TOOLS}", True
        if name == "submit_selection":
            try:
                parsed = SubmitSelectionIn.model_validate(args)
            except ValidationError as e:
                self.rejected += 1
                return f"submit_selection: invalid arguments: {e}", True
            check = check_selection(self.room, parsed.picks)
            if check.ok:
                self.accepted = parsed.picks
            else:
                self.rejected += 1
            return check.model_dump_json(), not check.ok
        try:
            return registry.call(name, args).model_dump_json(), False
        except ToolInputError as e:
            return str(e), True

    @property
    def gave_up(self) -> bool:
        return self.rejected >= MAX_RETRIES


# ---------------------------------------------------------------------------
# LangChain chat models (tests, or any other provider)
# ---------------------------------------------------------------------------


def run_agent(room: Room, llm, *, max_turns: int = MAX_TURNS) -> AgentResult:
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

    model = llm.bind_tools([t.as_langchain() for t in registry.select(AGENT_TOOLS)])
    messages = [SystemMessage(load_prompt(NODE)), HumanMessage(room_brief(room))]
    if notes := user_notes(room):
        messages.append(HumanMessage(notes))
    run = ToolExecutor(room)
    with room_context(room):
        for turn in range(1, max_turns + 1):
            ai = model.invoke(messages)
            messages.append(ai)
            calls = getattr(ai, "tool_calls", None) or []
            if not calls:
                messages.append(HumanMessage(NUDGE))
                continue
            for call in calls:
                content, _ = run(call["name"], call["args"])
                if run.accepted is not None:
                    return AgentResult(picks=run.accepted, turns=turn, rejected=run.rejected)
                if run.gave_up:
                    return AgentResult(picks=None, turns=turn, rejected=run.rejected,
                                       why=f"{run.rejected} selections failed the checks")
                messages.append(ToolMessage(content, tool_call_id=call["id"]))
    return AgentResult(picks=None, turns=max_turns, rejected=run.rejected,
                       why=f"no accepted selection after {max_turns} turns")


# ---------------------------------------------------------------------------
# Claude (official Anthropic SDK)
# ---------------------------------------------------------------------------


def claude_tools() -> list[dict]:
    return [{"name": t.name, "description": t.description, "input_schema": t.input_schema()}
            for t in registry.select(AGENT_TOOLS)]


class ClaudeAgent:
    """The Stylist's LLM on Claude. Pass it as `llm` to the stylist node.

    effort "medium" suits multistep tool use on Sonnet 5.5 and keeps cost down.
    Server-side fallbacks ("default") let the API retry a refused request on another model.
    """

    def __init__(self, client=None, model: str | None = None, effort: str = "medium",
                 max_tokens: int = 16000) -> None:
        if client is None:
            import anthropic
            from dotenv import load_dotenv

            load_dotenv(REPO_ROOT / ".env")  # ANTHROPIC_API_KEY; never committed (.gitignore)
            client = anthropic.Anthropic()
        self.client = client
        self.model = model or os.environ.get(MODEL_ENV, DEFAULT_MODEL)
        self.effort = effort
        self.max_tokens = max_tokens

    def _create(self, system: str, tools: list[dict], messages: list[dict]):
        return self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},     # system + tools + history are re-sent every turn
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def run(self, room: Room, *, max_turns: int = MAX_TURNS) -> AgentResult:
        system, tools = load_prompt(NODE), claude_tools()
        first = [{"type": "text", "text": room_brief(room)}]
        if notes := user_notes(room):
            first.append({"type": "text", "text": notes})
        messages: list[dict] = [{"role": "user", "content": first}]
        run = ToolExecutor(room)
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0}

        def result(picks, turn, why=""):
            return AgentResult(picks=picks, turns=turn, rejected=run.rejected, why=why, **usage)

        with room_context(room):
            for turn in range(1, max_turns + 1):
                resp = self._create(system, tools, messages)
                u = resp.usage
                usage["input_tokens"] += u.input_tokens + (u.cache_creation_input_tokens or 0)
                usage["output_tokens"] += u.output_tokens
                usage["cache_read_tokens"] += u.cache_read_input_tokens or 0
                if resp.stop_reason == "refusal":
                    return result(None, turn, "the model declined the request")
                # Append the full content (thinking blocks included, unchanged): append-only history.
                messages.append({"role": "assistant", "content": resp.content})
                uses = [b for b in resp.content if b.type == "tool_use"]
                if not uses:
                    messages.append({"role": "user", "content": NUDGE})
                    continue
                results = []
                for b in uses:
                    content, is_error = run(b.name, b.input)
                    if run.accepted is not None:
                        return result(run.accepted, turn)
                    if run.gave_up:
                        return result(None, turn, f"{run.rejected} selections failed the checks")
                    results.append({"type": "tool_result", "tool_use_id": b.id,
                                    "content": content, "is_error": is_error})
                messages.append({"role": "user", "content": results})  # all results in one message
        return result(None, max_turns, f"no accepted selection after {max_turns} turns")
