"""
test_assist.py

Owner: Ahmed
Purpose: Tests for POST /assist (read-only help mode), on the seeded demo room room_01.
The model is a fake that records its calls: no API key, no network.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app import store
from backend.app.main import app
from backend.app.routes import assist as assist_routes
from backend.app.routes.auth import current_user
from backend.schemas.api import User
from backend.schemas.room import Room, RoomInfo

ROOM_ID = "room_01"
OTHER_ROOM = "room_assist_other"


class FakeModel:
    """Duck-typed chat model: answers from a list in order, records every call."""

    def __init__(self, answers: list) -> None:
        self.answers = list(answers)
        self.calls: list[list] = []

    def invoke(self, messages):
        from langchain_core.messages import AIMessage

        self.calls.append(list(messages))
        return AIMessage(content=self.answers.pop(0))


@pytest.fixture(autouse=True)
def clean():
    yield
    app.dependency_overrides.clear()
    store.delete_room(OTHER_ROOM)


@pytest.fixture
def client():
    app.dependency_overrides[current_user] = lambda: User(
        id="u_test", name="Test", email="test@example.com", created_at=datetime.now(timezone.utc))
    return TestClient(app)


def use_model(model):
    app.dependency_overrides[assist_routes.assist_model_dep] = lambda: model


def ask(client, message, screen="result", room_id=ROOM_ID):
    body = {"screen": screen, "message": message}
    if room_id is not None:
        body["room_id"] = room_id
    return client.post("/api/assist", json=body)


# ---------------------------------------------------------------------------
# Access
# ---------------------------------------------------------------------------


def test_signed_out_is_401():
    res = TestClient(app).post("/api/assist", json={"screen": "setup", "message": "How do I measure?"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "unauthorized"


def test_someone_elses_room_is_404(client):
    info = RoomInfo(type="bedroom", width_cm=400, length_cm=350, height_cm=300, qibla_deg=250)
    store.create_room(Room(id=OTHER_ROOM, room=info), "u_someone_else")
    use_model(None)
    res = ask(client, "How big is my room?", room_id=OTHER_ROOM)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "room_not_found"


# ---------------------------------------------------------------------------
# Off topic
# ---------------------------------------------------------------------------


def test_off_topic_is_refused_without_an_answer_call(client):
    model = FakeModel(["OFF", "this answer must never be used"])
    use_model(model)
    res = ask(client, "Who will win the football match tonight?")
    assert res.status_code == 200
    assert "only help with your room" in res.json()["reply"]
    assert len(model.calls) == 1  # the topic check only, no answer call


def test_off_topic_without_model_uses_keywords_and_arabic(client):
    use_model(None)
    res = ask(client, "من سيفوز بالمباراة الليلة؟")
    assert res.status_code == 200
    assert "أستطيع المساعدة في غرفتك" in res.json()["reply"]


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


def test_normal_question_gets_the_model_answer_with_the_room_as_data(client):
    model = FakeModel(["ON", "Use the edit chat on this screen to move the bed, then confirm."])
    use_model(model)
    res = ask(client, "Can I move the bed?")
    assert res.status_code == 200
    assert res.json()["reply"] == "Use the edit chat on this screen to move the bed, then confirm."
    prompt = model.calls[1][-1].content
    assert "width_cm 420" in prompt                 # room summary from room_01
    assert "<user_data>" in prompt                  # message and summary fenced as data
    assert "Can I move the bed?" in prompt


def test_invented_price_is_blocked_and_regenerated(client):
    model = FakeModel(["ON", "That rug costs 99999 SAR.", "The prices are on your shopping list."])
    use_model(model)
    res = ask(client, "How much is the rug?", screen="shopping")
    assert res.json()["reply"] == "The prices are on your shopping list."
    assert len(model.calls) == 3
    assert "[guardrail]" in model.calls[2][-1].content  # the model was told why


def test_invented_price_every_time_gives_the_safe_fallback(client):
    model = FakeModel(["ON"] + ["It costs 99999 SAR."] * 3)
    use_model(model)
    res = ask(client, "How much is the rug?", screen="shopping")
    assert res.json()["reply"] == assist_routes.SAFE_FALLBACK
    assert "99999" not in res.json()["reply"]


def test_claude_style_content_blocks_are_read_as_text(client):
    blocks = [{"type": "text", "text": "Measure wall to wall "}, {"type": "text", "text": "at floor level."}]
    model = FakeModel([[{"type": "text", "text": "ON"}], blocks])
    use_model(model)
    res = ask(client, "How do I measure the room?", screen="setup")
    assert res.json()["reply"] == "Measure wall to wall at floor level."


def test_no_model_gives_the_canned_reply_for_the_screen(client):
    use_model(None)
    res = ask(client, "How do I measure the room?", screen="setup", room_id=None)
    assert res.status_code == 200
    assert res.json()["reply"].startswith("Measure wall to wall")


def test_no_model_answers_arabic_in_arabic(client):
    use_model(None)
    res = ask(client, "كيف أقيس الغرفة؟", screen="setup")
    assert res.json()["reply"].startswith("قِس من الجدار")


def test_model_error_falls_back_to_the_canned_reply(client):
    class Broken:
        def invoke(self, messages):
            raise RuntimeError("provider down")

    use_model(Broken())
    res = ask(client, "How do I pick a palette?", screen="taste")
    assert res.status_code == 200
    assert res.json()["reply"].startswith("Pick a palette")
