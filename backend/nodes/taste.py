"""
taste.py

Owner: Ahmed
Purpose: Taste node in the design graph. The Style DNA itself is built earlier, on the taste
screen (backend/app/routes/taste.py -> backend/tools/taste.py). This node only reports it on
screen 5 and lets the run go on when the user skipped the taste step.
Reads (Room state): style_dna. Writes: nothing.
"""

from __future__ import annotations

from backend.graph.events import step
from backend.graph.state import GraphState, node_update

NODE = "taste"
LABEL = "Taste"


def _label(tag: str) -> str:
    return tag.replace("_", " ").title()


def taste(state: GraphState) -> dict:
    room = state["room"]
    dna = room.style_dna
    if dna is None or not (dna.styles or dna.palette):
        text = "No taste picked yet, so the Stylist will use a neutral style."
    elif dna.styles:
        top = sorted(dna.styles.items(), key=lambda kv: kv[1], reverse=True)[:2]
        names = " and ".join(_label(t) for t, _ in top)
        feel = "warm" if dna.warmth >= 0.6 else "cool" if dna.warmth <= 0.4 else "balanced"
        text = f"Your style leans {names}, with a {feel} palette."
    else:
        text = f"Using your {len(dna.palette)}-colour palette."
    return node_update(NODE, room, events=[step(NODE, LABEL, text[:140])])
