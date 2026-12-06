"""
coordinator_agent.py

Owner: Person 4 (Space)
Purpose: The Coordinator as an agent (Claude Sonnet 5.5): it understands what the user writes in
the edit chat, calls the right tools, and answers in the user's language. Used by
POST /rooms/{id}/edit.
Reads (Room state): everything
Writes (Room state): nothing here (the route saves intake answers, and an edit after the user's yes)

One message:
1. The user's text is data (as_data). The room facts (from the Room state only) go in the same
   user turn, so the system prompt and the tool list stay the same bytes and are cached.
2. Claude calls tools (backend/tools/coordinator_tools.py) for up to MAX_ROUNDS rounds: read the
   room, search the catalog, save intake answers, propose changes (solved by the Solver, held
   until the user says yes), or pass on the user's yes / no to a waiting change.
3. Guardrail: every price and size in the reply must come from the catalog, the room, a tool
   result or the user's own message. Otherwise Claude is told which numbers are wrong and writes
   again (MAX_TRIES); after that the tool's own reply is sent.

Memory: one conversation per room, append-only (every response is stored exactly as it came
back, thinking included). After MAX_TURNS messages, or after anything goes wrong, the room's
conversation starts again: nothing is ever cut out of the middle.

Without Claude (no ANTHROPIC_API_KEY, the anthropic package missing, or any API error) the same
message goes through the rules in backend/tools/edits.py, so the route always answers.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.graph import guardrails as g
from backend.graph.guardrails import ProposedChange, check_numbers, find_numbers
from backend.graph.prompts import as_data, load_prompt
from backend.nodes.intake_questions import IntakeAnswers, _budget_from_text, missing, parse_free_text, to_intake
from backend.schemas.room import Intake, Room
from backend.tools import coordinator_tools as ct
from backend.tools.edits import CATEGORY_WORDS, HELP, Proposal, _first, parse_edit, propose_edit

log = logging.getLogger(__name__)

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"  # the project root, next to docker-compose.yml
ENV_KEYS = ("ANTHROPIC_API_KEY", "COORDINATOR_MODEL", "COORDINATOR_EFFORT")


def load_env(path: Path = ENV_FILE) -> None:
    """Read the Coordinator's settings from the project's .env when they are not already set
    (Docker passes them as real environment variables; a local run reads the file). Only
    ENV_KEYS are read, empty values are skipped, and nothing is ever printed or logged."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = raw.strip().partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip("'\"")
        if sep and key in ENV_KEYS and value and not os.environ.get(key):
            os.environ[key] = value


load_env()

NODE = "coordinator"
MODEL = os.environ.get("COORDINATOR_MODEL", "claude-sonnet-5-5")
EFFORT = os.environ.get("COORDINATOR_EFFORT", "medium")   # low | medium | high
MAX_TOKENS = 16000
MAX_ROUNDS = 6      # tool rounds for one message
MAX_TRIES = 3       # replies with an unknown number before the tool's own reply is sent
MAX_TURNS = 12      # user messages kept in one room's conversation, then it starts again
BETAS = ["server-side-fallback-2026-07-01"]
REFUSED = "I can only help with your room and its design."

_YES = {"yes", "yeah", "yep", "ok", "okay", "sure", "نعم", "ايه", "إيه", "ايوه", "إيوه", "اي", "أي", "اوكي", "اوك",
        "تمام", "موافق", "يلا", "زين", "طيب", "اعتمده", "أعتمده", "نفذ", "نفّذ"}
_NO = {"no", "nope", "لا", "لأ", "لاء", "مابي", "مابغى", "لاخلاص"}
_NO_PHRASES = {"ما ابي", "ما أبي", "ما ابغى", "ما أبغى", "خلاص لا", "no thanks", "not now"}
# A question asks for information; the rules answer it and never save or change anything for it.
_QUESTION_WORDS = {"وش", "ايش", "إيش", "شو", "كم", "هل", "وين", "ليش", "متى", "عندكم", "فيه", "في"}
_QUESTION_EN = ("what", "how", "which", "where", "why", "do you have", "is there", "are there", "any")
# ...unless it also asks for a change ("ممكن تشيل الأباجورة؟").
_EDIT_VERBS = ("شيل", "احذف", "أزل", "ازل", "أضف", "اضف", "ضيف", "حرك", "حرّك", "انقل", "غير", "غيّر", "بدل",
               "بدّل", "استبدل", "وسع", "وسّع", "كبر", "كبّر", "صغر", "صغّر", "ابي", "أبي", "ابغى", "أبغى", "نبي")
_EDIT_EN = ("remove", "delete", "add", "move", "change", "replace", "swap", "widen", "make", "put", "i want")


@dataclass
class AgentReply:
    reply: str
    proposal: Proposal | None = None   # waiting for the user's yes when proposal.room is set
    intake: Intake | None = None       # answers the user gave in words, to save
    decision: bool | None = None       # the user's yes / no to the change that was waiting
    used_llm: bool = False
    tools: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------- without Claude


def _words(text: str) -> list[str]:
    return [w.strip(".!؟?،,;:") for w in " ".join(text.lower().split()).split() if w.strip(".!؟?،,;:")]


def _has_en(text: str, phrases) -> bool:
    return any(re.search(rf"\b{re.escape(p)}\b", text) for p in phrases)


def _yes_no(words: list[str]) -> bool | None:
    """A short yes / no ("ايه تمام", "لا خلاص", "no thanks") to the change that is waiting.
    None when it is not one, or when it goes on with a new request ("طيب شيل اللمبة")."""
    if not words:
        return None
    two = " ".join(words[:2])
    if two in _NO_PHRASES:
        answer, rest = False, words[2:]
    elif words[0] in _NO:
        answer, rest = False, words[1:]
    elif words[0] in _YES:
        answer, rest = True, words[1:]
    else:
        return None
    if rest and (parse_edit(" ".join(rest)) is not None or len(rest) > 3):
        return None
    return answer


def _is_question(text: str, words: list[str]) -> bool:
    t = text.lower()
    asks = "؟" in t or "?" in t or any(w in _QUESTION_WORDS for w in words[:3]) or _has_en(t, _QUESTION_EN[:4])
    stems = {w for w in words} | {w[1:] for w in words if w[:1] in "وتين" and len(w) > 3}  # "تشيل", "وحرك"
    wants = any(w.startswith(v) for w in stems for v in _EDIT_VERBS) or _has_en(t, _EDIT_EN)
    return asks and not wants


def _answer(room: Room, text: str, catalog) -> str:
    """Answers from the Room state and the catalog only (the rules cannot talk about anything else)."""
    t = text.lower()
    if any(w in t for w in ("ممر", "walkway", "passage")):
        walk = ct.room_facts(room)["narrowest_walkway_cm"]
        return (f"The narrowest walkway is {walk:g} cm (the minimum is 60 cm)." if walk is not None
                else "The walkway is measured once every piece is placed.")
    if any(w in t for w in ("مجموع", "الإجمالي", "اجمالي", "total", "how much", "cost")) and room.items:
        return f"The pieces in your room come to {sum(i.price_sar for i in room.items):g} SAR."
    cat = _first(t, CATEGORY_WORDS)
    if cat is not None:
        limit = _budget_from_text(t)
        out = json.loads(ct.run_tool(ct.Turn(room, catalog), "search_catalog", {
            "category": cat, "max_price_sar": limit, "min_price_sar": None, "max_width_cm": None,
            "max_depth_cm": None, "style": None})[0])
        under = f" under {limit:g} SAR" if limit else ""
        if not out.get("found"):
            return f"No {cat.replace('_', ' ')}{under} in the catalog for this room."
        top = "; ".join(f"{p['name']} ({p['w_cm']:g} x {p['d_cm']:g} cm, {p['price_sar']:g} SAR)"
                        for p in out["products"][:3])
        return f"{out['found']} found{under}, for example: {top}."
    return f"I can only answer questions about the walkway, the total or the catalog right now. {HELP}"


def _with_rules(room: Room, message: str, catalog=None, pending=None) -> AgentReply:
    text = " ".join(message.lower().split())
    words = _words(text)
    if pending:
        answer = _yes_no(words)
        if answer is not None:
            return AgentReply("Done." if answer else "OK, nothing changes.", decision=answer)
    if _is_question(text, words):  # answered; nothing is saved or proposed for a question
        return AgentReply(_answer(room, text, catalog))
    req = parse_edit(message)
    found = parse_free_text(message)
    # "just me, 9k, cozy": who / budget make it intake answers, even with a word like "cozy" in it
    intake_first = bool(found.keys() & {"who", "budget"}) and (req is None or req.kind in ("cozy", "space"))
    if req is not None and not intake_first:
        proposal = propose_edit(room, message, catalog)
        return AgentReply(proposal.reply, proposal)
    if found.keys() & {"who", "budget", "priorities"}:
        budget = found.get("budget")
        intake = to_intake(IntakeAnswers(who=found.get("who", []), priorities=found.get("priorities", []),
                                         budget=budget if budget and 1000 <= budget <= 60000 else None),
                           room.intake)
        todo = missing(intake)
        return AgentReply("Saved your answers." + (f" Still to answer: {', '.join(todo)}." if todo else ""),
                          intake=intake)
    return AgentReply(f"I did not understand that. {HELP}")


# ------------------------------------------------------------------------- with Claude


@lru_cache
def _numbers_catalog() -> g.Catalog:
    return g.load_catalog()


def _texts(content) -> str:
    return "\n".join(b.text for b in content if getattr(b, "type", "") == "text").strip()


def _strings(obj) -> list[str]:
    """Every string inside tool results ("walkway 66 cm -> 90 cm" in a tool's reply)."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, (list, tuple)):
        return [s for v in obj for s in _strings(v)]
    return []


def _is_message(m: dict) -> bool:
    """A user turn that carries a message (not tool results or number feedback)."""
    c = m["content"]
    return isinstance(c, list) and bool(c) and c[0].get("type") == "text" and c[0]["text"].startswith("<room_facts>")


def _fallback(t: ct.Turn) -> str:
    if t.proposal is not None:
        return t.proposal.reply
    if t.decision is not None:
        return "Done." if t.decision else "OK, nothing changes."
    if t.intake is not None:
        todo = missing(t.intake)
        return "Saved your answers." + (f" Still to answer: {', '.join(todo)}." if todo else "")
    return "Sorry, I could not answer that. Try again in other words."


class CoordinatorAgent:
    """Claude with the Coordinator's tools, and one append-only conversation per room."""

    def __init__(self, client: Any = None, model: str = MODEL, effort: str = EFFORT):
        if client is None:
            import anthropic  # only needed when Claude is really used

            client = anthropic.Anthropic(max_retries=2, timeout=120)
        self.client, self.model, self.effort = client, model, effort
        self.system = load_prompt(NODE)
        self._history: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def reset(self, room_id: str | None = None) -> None:
        with self._lock:
            if room_id is None:
                self._history.clear()
            else:
                self._history.pop(room_id, None)

    def _create(self, messages: list[dict]):
        return self.client.beta.messages.create(
            model=self.model, max_tokens=MAX_TOKENS, system=self.system, tools=ct.TOOLS, messages=messages,
            output_config={"effort": self.effort}, cache_control={"type": "ephemeral"},
            betas=BETAS, fallbacks="default")

    def handle(self, room: Room, message: str, catalog: list[dict] | None = None,
               pending: list[ProposedChange] | None = None) -> AgentReply:
        t = ct.Turn(room, catalog, pending)
        with self._lock:
            past = self._history.get(room.id, [])
            turns = sum(1 for m in past if m["role"] == "user" and _is_message(m))
            messages = [] if turns >= MAX_TURNS else list(past)  # long enough: start again, never cut
        facts = json.dumps(ct.room_facts(room, pending), ensure_ascii=False)
        messages.append({"role": "user", "content": [
            {"type": "text", "text": f"<room_facts>\n{facts}\n</room_facts>"},
            {"type": "text", "text": as_data(message)}]})

        reply, tries, ok = "", 0, False
        for _ in range(MAX_ROUNDS + MAX_TRIES):
            resp = self._create(messages)
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                reply, ok = REFUSED, False
                break
            if resp.stop_reason == "tool_use":
                results = []
                for b in resp.content:
                    if b.type == "tool_use":
                        text, err = ct.run_tool(t, b.name, b.input)
                        results.append({"type": "tool_result", "tool_use_id": b.id, "content": text,
                                        **({"is_error": True} if err else {})})
                messages.append({"role": "user", "content": results})
                continue
            if resp.stop_reason == "pause_turn":
                continue
            reply = _texts(resp.content)
            check = check_numbers(reply, self._allowed(room, t, message))
            if reply and check.ok:
                ok = True
                break
            tries += 1
            if tries >= MAX_TRIES or not reply:
                break
            log.info("room %s: reply has numbers from nowhere: %s", room.id, [m.text for m in check.unknown])
            messages.append({"role": "user", "content": [{"type": "text", "text": check.feedback()}]})

        with self._lock:  # the conversation goes on only from a good reply; otherwise it starts again
            if ok:
                self._history[room.id] = messages
            else:
                self._history.pop(room.id, None)
        if not ok and reply != REFUSED:
            reply = _fallback(t)
        return AgentReply(reply, t.proposal, t.intake, t.decision, used_llm=True, tools=t.calls)

    @staticmethod
    def _allowed(room: Room, t: ct.Turn, message: str) -> g.AllowedNumbers:
        allowed = g.allowed_numbers(room, _numbers_catalog(), *t.outputs)
        if t.proposal is not None and t.proposal.room is not None:
            allowed = allowed.plus(t.proposal.room)
        quoted = [m for text in _strings(t.outputs) for m in find_numbers(text)]  # a tool's own sentences
        allowed = allowed.plus({"quoted_sar": [m.value for m in quoted if m.kind == "price"],
                                "quoted_cm": [m.value for m in quoted if m.kind == "size"]})
        said = find_numbers(message)  # the user's own numbers may be repeated back
        return allowed.plus({"said_sar": [m.value for m in said if m.kind == "price"],
                             "said_cm": [m.value for m in said if m.kind == "size"]})


# ------------------------------------------------------------------------- entry points


_agent: CoordinatorAgent | None = None


def get_llm() -> CoordinatorAgent | None:
    """The Claude agent, or None when it is not set up (the rules are used instead)."""
    global _agent
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    if _agent is None:
        try:
            _agent = CoordinatorAgent()
        except ImportError:
            return None
    return _agent


def handle_message(room: Room, message: str, llm: CoordinatorAgent | None = None,
                   catalog: list[dict] | None = None,
                   pending: list[ProposedChange] | None = None) -> AgentReply:
    """A user's free-text message -> reply, plus a proposal to confirm, intake answers, or a yes/no."""
    if llm is None:
        return _with_rules(room, message, catalog, pending)
    try:
        return llm.handle(room, message, catalog, pending)
    except Exception as exc:  # the API is down, the key is wrong...: the rules still answer
        if getattr(exc, "status_code", None):  # an API answer (401 wrong key, 429, 529...): one line is enough
            log.warning("room %s: Claude said %s, using the rules: %s", room.id, exc.status_code, exc)
        else:
            log.exception("room %s: Claude failed, using the rules", room.id)
        llm.reset(room.id)
        return _with_rules(room, message, catalog, pending)
