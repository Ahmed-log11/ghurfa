"""
intake_questions.py

Owner: Person 4 (Space)
Purpose: Fixed intake question set (tap-to-answer + free text) and parsing into structured fields.
Writes (Room state): intake

The questions match screen 3 in the frontend (components/design/copy.ts, StepQuestions.tsx):
who uses the room, budget, what matters most. There is no prayer question: prayer_area
stays False.

Answers come in two ways, and both end up in the same Intake:
- taps: the option indices the screen sends (or the option values),
- free text: what the user typed or said in the assistant, read with simple keyword
  rules (Arabic and English). No LLM: nothing here can invent a number.
Taps win over free text. The raw text is kept in intake.notes as data, never as instructions.

style_lead is the answer to the Stylist's question when the Style DNA mixes clashing styles
(GraphState.questions, answer_field "intake.style_lead"): the style that leads the room.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field

from backend.schemas.room import Intake, StyleTag

BUDGET_MIN, BUDGET_MAX, BUDGET_STEP = 1000, 60000, 500  # budget slider (the screen starts at 3,000 for now)
NOTES_MAX = 500


@dataclass(frozen=True)
class Option:
    value: str  # what goes into intake
    ar: str
    en: str


@dataclass(frozen=True)
class Question:
    id: str
    field: str  # Intake field it fills
    kind: str   # "multi" (pick any) or "range" (slider)
    ar: str
    en: str
    options: tuple[Option, ...] = ()


# Same order and options as the screen: index i on the screen is options[i] here.
QUESTIONS: tuple[Question, ...] = (
    Question("who", "users", "multi", "مين يستخدم الغرفة؟", "Who uses the room?", (
        Option("me", "أنا", "Me"),
        Option("couple", "زوجين", "A couple"),
        Option("kids", "أطفال", "Kids"),
        Option("guests", "ضيوف", "Guests"),
    )),
    Question("budget", "budget_sar", "range", "الميزانية", "Budget"),
    Question("priorities", "priorities", "multi", "وش أهم شي لك؟", "What matters most?", (
        Option("storage", "تخزين", "Storage"),
        Option("cozy", "دفء", "Cozy"),
        Option("work_desk", "مكتب للعمل", "Work desk"),
        Option("lighting", "إضاءة", "Lighting"),
        Option("space", "مساحة", "Space"),
    )),
)
_BY_ID = {q.id: q for q in QUESTIONS}


class IntakeAnswers(BaseModel):
    """Body of POST /rooms/{id}/intake. Every part is optional: send what the user answered."""

    model_config = {"extra": "forbid"}

    who: list[int | str] = Field(default_factory=list)          # option indices or values
    budget: float | None = Field(default=None, ge=BUDGET_MIN, le=BUDGET_MAX)
    priorities: list[int | str] = Field(default_factory=list)
    text: str | None = Field(default=None, max_length=2000)      # free text from the assistant
    style_lead: StyleTag | None = None   # the Stylist's question: which style leads the room


def questions(lang: str = "ar") -> list[dict]:
    """The question set for the screen, in one language."""
    out = []
    for q in QUESTIONS:
        item = {"id": q.id, "field": q.field, "kind": q.kind, "text": getattr(q, lang)}
        if q.kind == "multi":
            item["options"] = [{"value": o.value, "label": getattr(o, lang)} for o in q.options]
        else:
            item.update(min=BUDGET_MIN, max=BUDGET_MAX, step=BUDGET_STEP)
        out.append(item)
    return out


# ------------------------------------------------------------------------- taps


def _values(question_id: str, picked: list[int | str]) -> list[str]:
    """Option indices or values -> values, in the question's order, no duplicates."""
    opts = _BY_ID[question_id].options
    chosen = set()
    for p in picked:
        if isinstance(p, int):
            if not 0 <= p < len(opts):
                raise ValueError(f"{question_id}: option {p} does not exist (0-{len(opts) - 1})")
            chosen.add(opts[p].value)
        elif p in {o.value for o in opts}:
            chosen.add(p)
        else:
            raise ValueError(f"{question_id}: {p!r} is not an option")
    return [o.value for o in opts if o.value in chosen]


# ------------------------------------------------------------------------- free text

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

_KEYWORDS = {
    "who": {
        "me": ["أنا", "انا", "لحالي", "بروحي", "وحدي", "alone", "myself", "just me", "only me"],
        "couple": ["زوجين", "زوجي", "زوجتي", "زوج", "متزوج", "couple", "husband", "wife", "married"],
        "kids": ["أطفال", "اطفال", "عيال", "ولدي", "بنتي", "kids", "children", "child", "son", "daughter"],
        "guests": ["ضيوف", "ضيف", "guests", "guest", "visitors"],
    },
    "priorities": {
        "storage": ["تخزين", "دولاب", "دواليب", "أغراض", "اغراض", "storage", "closet", "wardrobe"],
        "cozy": ["دفء", "دافي", "دافئ", "دفى", "مريح", "cozy", "cosy", "warm", "comfortable"],
        "work_desk": ["مكتب", "أشتغل", "اشتغل", "أذاكر", "اذاكر", "دراسة", "desk", "work", "study"],
        "lighting": ["إضاءة", "اضاءة", "إنارة", "انارة", "نور", "lighting", "light", "bright"],
        "space": ["مساحة", "مساحه", "واسع", "وسيع", "فاضي", "space", "spacious", "roomy", "open"],
    },
}


def _has(text: str, word: str) -> bool:
    if re.fullmatch(r"[a-z ]+", word):
        return re.search(rf"\b{re.escape(word)}\b", text) is not None
    return word in text  # Arabic: prefixes like ال / و / ب attach to the word


def _budget_from_text(text: str) -> float | None:
    """'15000', '15,000', '15 ألف', '15k', '١٥ ألف ريال' -> 15000. None when there is no amount."""
    t = text.translate(_DIGITS).lower()
    for m in re.finditer(r"(\d+(?:[.,]\d+)*)\s*(k\b|ألف|الف|آلاف|الاف|thousand)?", t):
        raw, unit = m.group(1), m.group(2)
        if "," in raw and all(len(p) == 3 for p in raw.split(",")[1:]):
            num = float(raw.replace(",", ""))   # 15,000
        else:
            num = float(raw.replace(",", "."))  # 15.5 / 15,5
        value = num * 1000 if unit else num
        if value >= 100:  # skip small numbers like "2 kids"
            return value
    return None


def parse_free_text(text: str) -> dict:
    """What a free-text answer says about the questions. Only what is clearly there."""
    t = " ".join(text.lower().split())
    found: dict = {}
    for qid, table in _KEYWORDS.items():
        vals = [v for v, words in table.items() if any(_has(t, w) for w in words)]
        if qid == "who" and "couple" in vals and "me" in vals:
            vals.remove("me")  # "me and my wife" is a couple
        if vals:
            found[qid] = vals
    budget = _budget_from_text(t)
    if budget is not None:
        found["budget"] = budget
    return found


# ------------------------------------------------------------------------- answers -> Intake


def to_intake(answers: IntakeAnswers | dict, current: Intake | None = None) -> Intake:
    """Answers (taps and/or text) -> a new Intake. Fields the user did not answer keep their
    current value. prayer_area is never set here (no prayer question)."""
    a = answers if isinstance(answers, IntakeAnswers) else IntakeAnswers.model_validate(answers)
    base = (current or Intake()).model_dump()
    from_text = parse_free_text(a.text) if a.text else {}

    who = _values("who", a.who) or from_text.get("who", [])
    prios = _values("priorities", a.priorities) or from_text.get("priorities", [])
    budget = a.budget if a.budget is not None else from_text.get("budget")

    if who:
        base["users"] = ",".join(who)
    if prios:
        base["priorities"] = prios
    if budget is not None:
        base["budget_sar"] = float(budget)
    if a.style_lead is not None:
        base["style_lead"] = a.style_lead
    if a.text and a.text.strip():
        base["notes"] = " ".join(a.text.split())[:NOTES_MAX]
    return Intake.model_validate(base)


def missing(intake: Intake) -> list[str]:
    """Questions still unanswered, for the Coordinator to ask next."""
    out = []
    if not intake.users:
        out.append("who")
    if intake.budget_sar is None:
        out.append("budget")
    if not intake.priorities:
        out.append("priorities")
    return out


# ------------------------------------------------------------------------- saving


NODE = "coordinator"  # the Coordinator owns intake in FIELD_OWNERS


def apply_intake(room, answers: IntakeAnswers | dict):
    """Room with the answers saved into intake (ownership and the whole Room re-validated)."""
    from backend.graph.state import update_room

    return update_room(room, NODE, intake=to_intake(answers, room.intake))
