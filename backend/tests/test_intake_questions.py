"""
test_intake_questions.py

Owner: Person 4 (Space)
Purpose: Tests for the intake questions: taps and free text both end in a valid Intake.
"""

import pytest

from backend.nodes.intake_questions import (QUESTIONS, IntakeAnswers, missing, parse_free_text,
                                            questions, to_intake)
from backend.schemas.room import Intake


def test_questions_match_the_screen_and_have_no_prayer_question():
    assert [q.id for q in QUESTIONS] == ["who", "budget", "priorities"]
    ar = questions("ar")
    assert [o["label"] for o in ar[0]["options"]] == ["أنا", "زوجين", "أطفال", "ضيوف"]
    assert [o["label"] for o in ar[2]["options"]] == ["تخزين", "دفء", "مكتب للعمل", "إضاءة", "مساحة"]
    assert (ar[1]["min"], ar[1]["max"], ar[1]["step"]) == (1000, 60000, 500)
    assert not any("صلا" in str(q) or "prayer" in str(q) for q in questions("ar") + questions("en"))


def test_budget_starts_at_1000():
    assert to_intake({"budget": 1000}).budget_sar == 1000


def test_taps_become_intake():
    it = to_intake({"who": [1, 2], "budget": 15000, "priorities": [0, 4]})
    assert isinstance(it, Intake)
    assert (it.users, it.budget_sar, it.priorities) == ("couple,kids", 15000.0, ["storage", "space"])
    assert it.prayer_area is False


def test_values_work_like_indices_and_order_follows_the_screen():
    assert to_intake({"priorities": ["space", "storage", "space"]}).priorities == ["storage", "space"]


def test_bad_taps_are_rejected():
    with pytest.raises(ValueError):
        to_intake({"who": [9]})
    with pytest.raises(ValueError):
        to_intake({"priorities": ["pool"]})
    with pytest.raises(ValueError):
        to_intake({"budget": 500})  # under the 1,000 minimum
    with pytest.raises(ValueError):
        IntakeAnswers.model_validate({"prayer": True})  # no such question


@pytest.mark.parametrize("text, who, budget, prios", [
    ("أنا وزوجتي، ميزانيتنا ١٥ ألف ونبي تخزين ومساحة", ["couple"], 15000, ["storage", "space"]),
    ("me and my wife, around 20k, we want it cozy and bright", ["couple"], 20000, ["cozy", "lighting"]),
    ("غرفة للعيال فيها مكتب للمذاكرة، الميزانية 8,500 ريال", ["kids"], 8500, ["work_desk"]),
    ("just me, 30000 SAR", ["me"], 30000, None),
])
def test_free_text_is_read(text, who, budget, prios):
    found = parse_free_text(text)
    assert found.get("who") == who and found.get("budget") == budget and found.get("priorities") == prios


def test_small_numbers_are_not_a_budget():
    assert "budget" not in parse_free_text("عندي 2 أطفال")


def test_taps_win_and_text_fills_the_rest_and_is_kept_as_notes():
    it = to_intake({"who": [0], "text": "my wife too, budget 12000, need storage"})
    assert it.users == "me"                      # the tap wins
    assert it.budget_sar == 12000 and it.priorities == ["storage"]
    assert it.notes == "my wife too, budget 12000, need storage"


def test_unanswered_fields_keep_their_current_value():
    current = to_intake({"who": [1], "budget": 9000})
    it = to_intake({"priorities": [1]}, current)
    assert (it.users, it.budget_sar, it.priorities) == ("couple", 9000.0, ["cozy"])
    assert missing(it) == [] and missing(Intake()) == ["who", "budget", "priorities"]


# ------------------------------------------------------------------ saving into the Room


def _sample():
    import json
    from pathlib import Path

    from backend.schemas.room import Room
    path = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
    return Room.model_validate(json.loads(path.read_text(encoding="utf-8")))


def test_apply_intake_changes_only_intake():
    from backend.nodes.intake_questions import apply_intake

    room = _sample()
    before = room.model_dump()
    new = apply_intake(room, {"who": [2], "budget": 20000})
    assert room.model_dump() == before  # input untouched
    assert (new.intake.users, new.intake.budget_sar) == ("kids", 20000.0)
    assert new.intake.priorities == room.intake.priorities  # not answered: kept
    assert new.model_dump(exclude={"intake"}) == room.model_dump(exclude={"intake"})


# ------------------------------------------------------------------ POST /rooms/{id}/intake


@pytest.fixture
def client():
    pytest.importorskip("httpx")
    from backend.tests.coordinator_helpers import signed_in_client

    with signed_in_client() as c:
        yield c


def test_route_saves_taps_and_reports_what_is_missing(client):
    from backend.app import store

    r = client.post("/api/rooms/room_01/intake", json={"who": [1], "budget": 15000})
    assert r.status_code == 200
    body = r.json()
    assert body["intake"]["users"] == "couple" and body["intake"]["budget_sar"] == 15000
    assert store.get_room("room_01").intake.users == "couple"
    r = client.post("/api/rooms/room_01/intake", json={"text": "نبي تخزين ومساحة"})
    assert r.json()["intake"]["priorities"] == ["storage", "space"]
    assert r.json()["missing"] == []


def test_route_errors_use_the_team_format(client):
    r = client.post("/api/rooms/nope/intake", json={"who": [0]})
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"
    r = client.post("/api/rooms/room_01/intake", json={"who": [9]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    r = client.post("/api/rooms/room_01/intake", json={"budget": 500})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"


def test_route_needs_sign_in():
    from fastapi.testclient import TestClient

    from backend.app.main import app

    r = TestClient(app).post("/api/rooms/room_01/intake", json={"who": [0]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


def test_the_stylists_style_question_is_saved():
    """GraphState.questions asks "which style leads?" with answer_field intake.style_lead."""
    before = Intake(users="couple", budget_sar=9000)
    after = to_intake({"style_lead": "minimal"}, before)
    assert after.style_lead == "minimal" and (after.users, after.budget_sar) == ("couple", 9000)
    assert to_intake({"who": [0]}, after).style_lead == "minimal"  # kept when not answered again
    with pytest.raises(ValueError):
        IntakeAnswers.model_validate({"style_lead": "baroque"})  # only the team's style tags


def test_route_saves_the_style_lead(client):
    from backend.app import store

    r = client.post("/api/rooms/room_01/intake", json={"style_lead": "classic_gulf"})
    assert r.status_code == 200 and r.json()["intake"]["style_lead"] == "classic_gulf"
    assert store.get_room("room_01").intake.style_lead == "classic_gulf"
