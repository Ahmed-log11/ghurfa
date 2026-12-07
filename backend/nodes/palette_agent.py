"""
palette_agent.py

Owner: Raghad (taste screen, handed over by Ahmed)
Purpose: The taste screen's palette agent (POST /rooms/{id}/taste/suggest): the user picked one
colour (and one of its shades); Claude suggests three palettes that suit it, each with a short
name and reason, for the user to pick from.
Reads (Room state): room.type. Writes: nothing (the picked palette is saved by POST /taste/palette).

1. The facts (the colour, the room type, the language) go in the user turn; the system prompt and
   tools stay the same bytes and are cached.
2. Claude may look at shades and check drafts with palette_info, then calls submit_palettes.
3. Guardrail (backend/tools/palette_tools.check_palettes): 3 palettes of 5 real #RRGGBB colours,
   each with the user's colour and a light and a dark colour. Otherwise submit fails with the
   reasons and Claude fixes them (MAX_TRIES); after that the rules' palettes are used.

Without Claude (no ANTHROPIC_API_KEY, the anthropic package missing, any API error, or no valid
submit) the rules suggest the palettes (palette_tools.rules_palettes).
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from backend.graph.prompts import load_prompt
from backend.nodes.coordinator_agent import BETAS, MAX_TOKENS, MODEL
from backend.tools import palette_tools as pt
from backend.tools.palette_tools import Lang, Palette, PaletteTurn

log = logging.getLogger(__name__)

PROMPT = "taste_palettes"
EFFORT = os.environ.get("PALETTE_AGENT_EFFORT", "low")   # the user waits on the screen: keep it quick
MAX_ROUNDS = 4      # tool rounds
MAX_TRIES = 3       # failed submits before the rules take over


class PaletteAgent:
    """Claude with the palette tools. No memory: each colour is a new question."""

    def __init__(self, client: Any = None, model: str = MODEL, effort: str = EFFORT):
        if client is None:
            import anthropic  # only needed when Claude is really used

            client = anthropic.Anthropic(max_retries=2, timeout=60)
        self.client, self.model, self.effort = client, model, effort
        self.system = load_prompt(PROMPT)

    def _create(self, messages: list[dict]):
        return self.client.beta.messages.create(
            model=self.model, max_tokens=MAX_TOKENS, system=self.system, tools=pt.TOOLS, messages=messages,
            output_config={"effort": self.effort}, cache_control={"type": "ephemeral"},
            betas=BETAS, fallbacks="default")

    def suggest(self, base: str, room_type: str, lang: Lang) -> list[Palette] | None:
        """Claude's palettes, or None when it did not reach valid ones (the rules are used then)."""
        t = PaletteTurn(base)
        facts = {"base_color": t.base, "room_type": room_type, "language": lang}
        messages: list[dict] = [{"role": "user", "content": [
            {"type": "text", "text": f"<palette_facts>\n{json.dumps(facts, ensure_ascii=False)}\n</palette_facts>"}]}]
        tries = 0
        for _ in range(MAX_ROUNDS + MAX_TRIES):
            resp = self._create(messages)
            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "pause_turn":
                continue
            if resp.stop_reason != "tool_use":
                return None  # refusal, or text without palettes
            results = []
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                text, err = pt.run_tool(t, b.name, b.input)
                if b.name == "submit_palettes" and err:
                    tries += 1
                    if tries >= MAX_TRIES:
                        return None
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": text,
                                **({"is_error": True} if err else {})})
            if t.palettes is not None:
                return [p.model_copy(update={"colors": pt.light_to_dark(p.colors)}) for p in t.palettes]
            messages.append({"role": "user", "content": results})
        return None


# ------------------------------------------------------------------------- entry points


_agent: PaletteAgent | None = None


def get_llm() -> PaletteAgent | None:
    """The Claude agent, or None when it is not set up (the rules are used instead)."""
    global _agent
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    if _agent is None:
        try:
            _agent = PaletteAgent()
        except ImportError:
            return None
    return _agent


def suggest_palettes(base: str, room_type: str, lang: Lang = "ar",
                     llm: PaletteAgent | None = None) -> tuple[list[Palette], bool]:
    """Three palettes for one colour, and whether Claude made them (False = the rules did)."""
    base = base.upper()
    if llm is not None:
        try:
            palettes = llm.suggest(base, room_type, lang)
        except Exception as exc:  # the API is down, the key is wrong...: the rules still suggest
            if getattr(exc, "status_code", None):
                log.warning("Claude said %s, the rules suggest the palettes: %s", exc.status_code, exc)
            else:
                log.exception("the palette agent failed, using the rules")
            palettes = None
        if palettes:
            return palettes, True
    return pt.rules_palettes(base, lang), False
