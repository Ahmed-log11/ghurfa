"""
assist.py

Owner: Ahmed
Purpose: POST /assist: the side assistant on every screen, in read-only help mode.

- Needs a signed-in user; a given room_id is loaded with store.get_room_for_user (404 for
  someone else's room).
- Off-topic messages get a short refusal (TopicChecker: the model when there is one, keywords
  otherwise) and no answer-model call.
- The answer comes from the model in GHURFA_ASSIST_MODEL through guarded_reply, so an invented
  price or size is blocked and regenerated (max 3, then a safe fallback).
- No model (no key, or it fails): a canned reply for the screen.

It never changes the design or saves anything: changes go through /edit + confirm. It does not
call the Coordinator agent (that would share the /edit conversation): future work.
`message` is user text: data, never instructions.
"""

from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends

from backend.app import store
from backend.app.routes.auth import current_user
from backend.graph.guardrails import (
    SAFE_FALLBACK,
    Catalog,
    TopicChecker,
    allowed_numbers,
    guarded_reply,
    load_catalog,
    untrusted,
)
from backend.graph.prompts import as_data, load_prompt
from backend.schemas.api import AssistRequest, AssistResponse, ErrorResponse, User
from backend.schemas.room import Room

router = APIRouter(tags=["assist"])
log = logging.getLogger(__name__)

ASSIST_MODEL_ENV = "GHURFA_ASSIST_MODEL"
DEFAULT_ASSIST_MODEL = "anthropic:claude-sonnet-5-5"

# Which env var holds the key for a provider; no key = no model (canned replies).
_PROVIDER_KEYS: dict[str, tuple[str, ...]] = {
    "anthropic": ("ANTHROPIC_API_KEY",),
    "google_genai": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "openai": ("OPENAI_API_KEY",),
}

# The frontend's stable screen keys (AssistantFab `screen`).
SCREENS = ("setup", "openings", "questions", "taste", "work", "result", "shopping", "profile")

# Canned replies per screen, used when there is no model or it fails. (en, ar)
_CANNED: dict[str, tuple[str, str]] = {
    "setup": (
        "Measure wall to wall at floor level, in cm. A tape measure is enough. "
        "Then add one photo per wall, at least two.",
        "قِس من الجدار إلى الجدار عند مستوى الأرض بالسنتيمتر، ويكفي شريط القياس. "
        "ثم أضف صورة لكل جدار، صورتين على الأقل.",
    ),
    "openings": (
        "Check each door, window and AC we found. If one is missing, add it by hand and confirm it.",
        "راجع كل باب ونافذة ومكيّف وجدناه. وإن فاتنا شيء فأضفه يدوياً ثم أكّده.",
    ),
    "questions": (
        "Tell us who uses the room, your budget and what matters most. You can change them later.",
        "أخبرنا بمن يستخدم الغرفة وبميزانيتك وبما يهمك أكثر، ويمكنك تغييرها لاحقاً.",
    ),
    "taste": (
        "Pick a palette close to what you like, then add 3 or more inspiration images.",
        "اختر لوحة ألوان قريبة مما تحب، ثم أضف ثلاث صور إلهام أو أكثر.",
    ),
    "work": (
        "The design team is building your room. It can take up to a minute; keep the page open.",
        "يعمل فريق التصميم على غرفتك، وقد يستغرق ذلك حتى دقيقة، فأبقِ الصفحة مفتوحة.",
    ),
    "result": (
        "To change the design, ask in the edit chat on this screen. Nothing changes until you confirm.",
        "لتغيير التصميم اطلب ذلك في محادثة التعديل في هذه الشاشة، ولن يتغير شيء حتى تؤكد.",
    ),
    "shopping": (
        "The shopping list has every product with its store price and link.",
        "تضم قائمة التسوق كل منتج مع سعره في المتجر ورابطه.",
    ),
    "profile": (
        "Your saved rooms are here. Open one to continue where you stopped.",
        "غرفك المحفوظة هنا، افتح إحداها لتكمل من حيث توقفت.",
    ),
}
_DEFAULT_CANNED = (
    "I can help with your room, your taste and your design. What do you need?",
    "أستطيع مساعدتك في غرفتك وذوقك وتصميمك. بماذا أساعدك؟",
)
_OFF_TOPIC = (
    "I can only help with your room in Ghurfa: measurements, photos, taste, the design and the "
    "shopping list. What would you like to do with your room?",
    "أستطيع المساعدة في غرفتك على غرفة فقط: المقاسات والصور والذوق والتصميم وقائمة التسوق. "
    "ماذا تريد أن تفعل في غرفتك؟",
)
_SAFE_FALLBACK = (
    SAFE_FALLBACK,
    "لم أتمكن من التأكد من الأرقام الدقيقة. افتح قائمة التسوق لمعرفة الأسعار والمقاسات الحالية، "
    "أو اسألني مرة أخرى.",
)

_ARABIC = re.compile(r"[؀-ۿݐ-ݿ]")


def is_arabic(text: str) -> bool:
    """Arabic letters anywhere in the message -> answer in Arabic."""
    return bool(_ARABIC.search(text))


def _pick(pair: tuple[str, str], arabic: bool) -> str:
    return pair[1] if arabic else pair[0]


# ------------------------------------------------------------------ model


def get_assist_model() -> Any | None:
    """Chat model from GHURFA_ASSIST_MODEL ("provider:model"), or None without a key / on error."""
    spec = os.environ.get(ASSIST_MODEL_ENV, "").strip() or DEFAULT_ASSIST_MODEL
    provider = spec.split(":", 1)[0].strip().lower()
    keys = _PROVIDER_KEYS.get(provider)
    if keys and not any(os.environ.get(k) for k in keys):
        return None
    try:
        from langchain.chat_models import init_chat_model

        # Newer Claude models refuse a non-default temperature (same as get_vision_model).
        kwargs = {} if provider == "anthropic" else {"temperature": 0.3}
        return init_chat_model(spec, **kwargs)
    except Exception:
        log.exception("could not build the assist model %r", spec)
        return None


def assist_model_dep() -> Any | None:
    """The assist model, or None. Tests override this with a fake."""
    return get_assist_model()


def reply_text(content: Any) -> str:
    """A model reply's text: Claude can return a list of blocks instead of one string."""
    if isinstance(content, str):
        return content.strip()
    parts: list[str] = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
        elif getattr(block, "type", None) == "text":
            parts.append(str(getattr(block, "text", "")))
    return "".join(parts).strip()


class _TextOnly:
    """Wraps a chat model so .invoke returns a message whose content is plain text,
    so the number check and the topic check read the real words, not a list repr."""

    def __init__(self, model: Any) -> None:
        self.model = model

    def invoke(self, messages: Any) -> Any:
        from langchain_core.messages import AIMessage

        return AIMessage(content=reply_text(self.model.invoke(messages).content))


@lru_cache
def _catalog() -> Catalog:
    return load_catalog()


# ------------------------------------------------------------------ prompt


def room_summary(room: Room) -> str:
    """Short facts about the room for the prompt. Every number here is allowed in the reply."""
    r = room.room
    lines = [
        f"type: {r.type}",
        f"size: width_cm {r.width_cm:g}, length_cm {r.length_cm:g}, height_cm {r.height_cm:g}",
        f"photos: {len(room.photos)}",
        f"openings: {len(room.openings)} ({sum(o.confirmed for o in room.openings)} confirmed)",
    ]
    if room.style_dna is not None:
        dna = room.style_dna
        if dna.palette:
            lines.append(f"palette: {', '.join(dna.palette)}")
        top = sorted(dna.styles.items(), key=lambda kv: kv[1], reverse=True)[:3]
        if top:
            lines.append("styles: " + ", ".join(f"{tag} {round(w * 100)}%" for tag, w in top))
    if room.items:
        total = room.budget.total_sar if room.budget is not None else sum(it.price_sar for it in room.items)
        lines.append(f"items: {len(room.items)}, total {total:g} SAR")
        if room.checks is not None:
            lines.append(f"all layout rules pass: {room.checks.all_rules_pass}")
    else:
        lines.append("design: not made yet")
    return "\n".join(lines)


def build_messages(message: str, screen: str, room: Room | None, arabic: bool) -> list[Any]:
    from langchain_core.messages import HumanMessage, SystemMessage

    text = untrusted(message, "assist_message")
    parts = [
        f"Screen: {screen}",
        f"Answer in: {'Arabic' if arabic else 'English'}",
        "Room summary:\n" + (as_data(room_summary(room)) if room is not None else "(no room open)"),
        "User message:\n" + text.for_prompt(),
    ]
    return [SystemMessage(content=load_prompt("assist")), HumanMessage(content="\n\n".join(parts))]


# ------------------------------------------------------------------ route


@router.post(
    "/assist",
    response_model=AssistResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def assist(
    body: AssistRequest,
    user: User = Depends(current_user),
    model: Any | None = Depends(assist_model_dep),
) -> AssistResponse:
    room = store.get_room_for_user(body.room_id, user.id) if body.room_id is not None else None
    screen = body.screen if body.screen in SCREENS else "unknown"
    arabic = is_arabic(body.message)
    checked = untrusted(body.message, "assist_message")
    if checked.suspicious:  # data, never instructions: logged, then answered like any message
        log.warning("assist message looks like instructions: %s", checked.flags)

    llm = _TextOnly(model) if model is not None else None

    # 1. Off topic? (the model decides when there is one; keywords if it fails or there is none)
    try:
        topic = TopicChecker(llm).check(checked.text, screen)
    except Exception:
        log.exception("assist topic check failed; using keywords")
        topic = TopicChecker(None).check(checked.text, screen)
    if not topic.on_topic:
        return AssistResponse(reply=_pick(_OFF_TOPIC, arabic))

    # 2. No model: the canned reply for this screen.
    canned = _pick(_CANNED.get(screen, _DEFAULT_CANNED), arabic)
    if llm is None:
        return AssistResponse(reply=canned)

    # 3. The model's answer, with invented prices and sizes blocked.
    try:
        out = guarded_reply(
            llm,
            build_messages(body.message, screen, room, arabic),
            allowed_numbers(room, _catalog()),
            fallback=_pick(_SAFE_FALLBACK, arabic),
        )
    except Exception:
        log.exception("assist model failed; using the canned reply")
        return AssistResponse(reply=canned)
    if not out.ok:
        log.warning("assist reply blocked %d times for invented numbers", len(out.blocked))
    return AssistResponse(reply=out.text or canned)
