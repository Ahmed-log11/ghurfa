"""
_template.py

Owner: Ahmed
Purpose: Example node everyone copies: inputs, outputs, prompt location, tool calls,
event emitting, retry limit.

HOW TO MAKE YOUR NODE FROM THIS FILE
1. Copy this file to backend/nodes/<your_node>.py. Set NODE and LABEL.
2. Add your node id to FIELD_OWNERS in backend/graph/state.py with the fields you write
   (ask Ahmed in a PR: that file is shared).
3. Put your tools in backend/tools/<your_area>.py with @tool(...). Numbers (prices, sizes)
   only ever come from tools.
4. If you call an LLM, put the system prompt in backend/prompts/<your_node>.md and wrap
   any user or uploaded text with as_data(...).
5. Return node_update(...) with at least one step event. Never edit the Room in place.
6. Copy backend/tests/test_template.py to test your node on data/rooms/sample_room.json.

What this example does: reads the palette in style_dna, gets a warmth score from a tool,
writes style_dna.warmth, and tells screen 5 what it did.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from backend.graph.events import STEP_TEXT_MAX, step
from backend.graph.prompts import as_data, load_prompt
from backend.graph.state import GraphState, node_update
from backend.schemas.room import HEX_COLOR_PATTERN
from backend.tools.registry import ToolInputError, registry, tool

# ---------------------------------------------------------------------------
# 1. Identity: used in events, FIELD_OWNERS and the graph
# ---------------------------------------------------------------------------

NODE = "template_example"     # snake_case, unique
LABEL = "Example"             # what the user sees on screen 5
MAX_RETRIES = 3               # docs/API.md: every loop stops after 3 tries

# ---------------------------------------------------------------------------
# 2. Tools: normally in backend/tools/<area>.py, here inline so the example is one file
# ---------------------------------------------------------------------------


class PaletteWarmthIn(BaseModel):
    colors: list[str] = Field(min_length=1, max_length=8)

    model_config = {"json_schema_extra": {"examples": [{"colors": ["#E8DCC8", "#B85C38"]}]}}


class PaletteWarmthOut(BaseModel):
    warmth: float = Field(ge=0, le=1)  # 0 = cool, 1 = warm


@tool(
    name="example_palette_warmth",
    description="Score how warm a colour palette is, from 0 (cool) to 1 (warm).",
    input=PaletteWarmthIn,
    output=PaletteWarmthOut,
)
def example_palette_warmth(args: PaletteWarmthIn) -> PaletteWarmthOut:
    import re

    shifts = []
    for c in args.colors:
        if not re.match(HEX_COLOR_PATTERN, c):
            raise ValueError(f"not a #RRGGBB colour: {c}")
        r, b = int(c[1:3], 16), int(c[5:7], 16)
        shifts.append((r - b) / 255)  # red-heavy = warm, blue-heavy = cool
    warmth = 0.5 + sum(shifts) / len(shifts) / 2
    return PaletteWarmthOut(warmth=round(min(1.0, max(0.0, warmth)), 2))


# ---------------------------------------------------------------------------
# 3. Helpers
# ---------------------------------------------------------------------------


def fit(text: str) -> str:
    """Step text must be at most 140 characters. Cut long (LLM) text instead of crashing."""
    text = " ".join(text.split())
    return text if len(text) <= STEP_TEXT_MAX else text[: STEP_TEXT_MAX - 1].rstrip() + "…"


def describe_with_llm(llm, warmth: float, user_note: str | None) -> str:
    """Optional LLM step: shows where the prompt lives and how user text is passed as data.

    `llm` is any LangChain chat model. The number comes from the tool, the LLM only words it.
    """
    from langchain_core.messages import HumanMessage, SystemMessage

    messages = [
        SystemMessage(load_prompt(NODE)),
        HumanMessage(f"Warmth score from the tool: {warmth}"),
    ]
    if user_note:
        messages.append(HumanMessage(as_data(user_note)))
    return str(llm.invoke(messages).content)


# ---------------------------------------------------------------------------
# 4. The node: GraphState in, partial update out
# ---------------------------------------------------------------------------


def template_example(state: GraphState, llm=None) -> dict:
    """Reads: style_dna.palette (and intake.notes for the LLM). Writes: style_dna.warmth."""
    room = state["room"]
    dna = room.style_dna

    # Inputs missing: say so on screen 5 and change nothing.
    if dna is None or not dna.palette:
        return node_update(NODE, room, events=[step(NODE, LABEL, "No palette yet, skipping.")])

    # Tool call with a retry limit. A deterministic tool won't fail twice, but LLM-driven
    # calls can, and every loop in this project stops after MAX_RETRIES.
    result: PaletteWarmthOut | None = None
    for _ in range(MAX_RETRIES):
        try:
            result = registry.call("example_palette_warmth", {"colors": dna.palette})
            break
        except ToolInputError:
            continue
    if result is None:
        return node_update(NODE, room, events=[step(NODE, LABEL, "Could not read the palette.")])

    # Event text: plain template, or LLM wording if a model is passed in.
    if llm is not None:
        note = room.intake.notes if room.intake else None
        text = describe_with_llm(llm, result.warmth, note)
    else:
        feel = "warm" if result.warmth >= 0.6 else "cool" if result.warmth <= 0.4 else "balanced"
        text = f"Your palette feels {feel} ({result.warmth})."

    # Write only owned fields, as a new object.
    new_dna = dna.model_copy(update={"warmth": result.warmth})
    return node_update(NODE, room, events=[step(NODE, LABEL, fit(text))], style_dna=new_dna)
