"""
test_palette_agent.py

Owner: Raghad (taste screen, handed over by Ahmed)
Purpose: Tests for the taste screen's palette agent: shades, the palette guardrail, the rules'
palettes, the Claude loop (with a scripted fake client: no API key, no network) and the
/taste/shades and /taste/suggest routes.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.routes import taste as taste_routes
from backend.nodes import palette_agent
from backend.nodes.palette_agent import PaletteAgent, suggest_palettes
from backend.tests.test_coordinator_agent import FakeClient, results, said, text, tool
from backend.tools import palette_tools as pt
from backend.tools.palette_tools import Palette

ROOM_ID = "room_01"
BASE = "#B85C38"
COLOURS = ["#B85C38", "#3E5566", "#F6F4EF", "#7A1F2B", "#2F2F2F", "#A3B27C", "#E9DCC4"]


def good(base: str = BASE) -> list[dict]:
    """Three palettes that pass the guardrail, as Claude would send them."""
    return [{"name": p.name, "why": p.why, "colors": p.colors} for p in pt.rules_palettes(base, "ar")]


def agent(*responses) -> PaletteAgent:
    return PaletteAgent(client=FakeClient(*responses))


# ------------------------------------------------------------------------- shades


@pytest.mark.parametrize("color", COLOURS)
def test_shades_run_light_to_dark_and_keep_the_colour(color):
    sh = pt.shades(color)
    assert len(sh) == pt.SHADES and color in sh
    levels = [pt.lightness(c) for c in sh]
    assert levels == sorted(levels, reverse=True)


def test_shades_are_calm():
    import colorsys

    for c in pt.shades("#FF0000"):
        if c == "#FF0000":
            continue
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        assert colorsys.rgb_to_hls(r, g, b)[2] <= pt.MAX_SHADE_SAT + 0.01


# ------------------------------------------------------------------------- guardrail and rules


@pytest.mark.parametrize("color", COLOURS)
@pytest.mark.parametrize("lang", ["ar", "en"])
def test_rules_palettes_pass_the_guardrail(color, lang):
    palettes = pt.rules_palettes(color, lang)
    assert pt.check_palettes(palettes, color) == []
    for p in palettes:
        assert p.colors == pt.light_to_dark(p.colors)


def test_guardrail_says_what_is_wrong():
    ok = [Palette.model_validate(p) for p in good()]
    assert any("exactly 3" in e for e in pt.check_palettes(ok[:2], BASE))
    no_base = ok[0].model_copy(update={"colors": ["#F4EFE6", "#DDD3C4", "#8C6B4A", "#5C4033", "#3E3226"]})
    assert any("must include" in e for e in pt.check_palettes([no_base, ok[1], ok[2]], BASE))
    flat = ok[0].model_copy(update={"colors": [BASE, "#BA5E3A", "#B65A36", "#BC603C", "#B45834"]})
    assert any("light and a dark" in e for e in pt.check_palettes([flat, ok[1], ok[2]], BASE))
    assert any("same colours" in e for e in pt.check_palettes([ok[0], ok[0], ok[1]], BASE))


# ------------------------------------------------------------------------- the Claude loop


def test_agent_palettes_are_used_and_ordered():
    a = agent(said(tool("shades", color=BASE)), said(tool("submit_palettes", palettes=good())))
    palettes, used = suggest_palettes(BASE, "bedroom", "ar", a)
    assert used and len(palettes) == 3
    assert all(p.colors == pt.light_to_dark(p.colors) for p in palettes)
    first = a.client.requests[0]
    assert first["tools"] == pt.TOOLS and '"base_color": "#B85C38"' in first["messages"][0]["content"][0]["text"]
    assert results(a.client.requests[1])["toolu_shades_0"].get("is_error") is None


def test_a_bad_submit_is_sent_back_then_fixed():
    bad = good()
    bad[0]["colors"] = ["#F4EFE6", "#DDD3C4", "#8C6B4A", "#5C4033", "#3E3226"]  # no base colour
    a = agent(said(tool("submit_palettes", 0, palettes=bad)), said(tool("submit_palettes", 1, palettes=good())))
    palettes, used = suggest_palettes(BASE, "majlis", "en", a)
    assert used and len(palettes) == 3
    back = results(a.client.requests[1])["toolu_submit_palettes_0"]
    assert back["is_error"] and "must include" in back["content"]


def test_rules_take_over_after_too_many_bad_submits():
    bad = good()[:2]
    a = agent(*[said(tool("submit_palettes", i, palettes=bad)) for i in range(palette_agent.MAX_TRIES)])
    palettes, used = suggest_palettes(BASE, "bedroom", "ar", a)
    assert not used and palettes == pt.rules_palettes(BASE, "ar")


def test_text_without_palettes_or_an_api_error_falls_back_to_rules():
    for response in (said(text("Here are some ideas")), RuntimeError("API down")):
        palettes, used = suggest_palettes(BASE, "bedroom", "ar", agent(response))
        assert not used and palettes == pt.rules_palettes(BASE, "ar")


def test_no_api_key_means_no_agent():
    assert palette_agent.get_llm() is None  # conftest.py removes the keys


# ------------------------------------------------------------------------- routes


@pytest.fixture
def client():
    from backend.app.routes.auth import current_user
    from backend.schemas.api import User

    app.dependency_overrides[current_user] = lambda: User(
        id="u_test", name="Test", email="test@example.com", created_at=datetime.now(timezone.utc)
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_shades_route(client):
    r = client.post(f"/api/rooms/{ROOM_ID}/taste/shades", json={"color": "#b85c38"})
    assert r.status_code == 200 and r.json()["shades"] == pt.shades(BASE)
    assert client.post(f"/api/rooms/{ROOM_ID}/taste/shades", json={"color": "red"}).status_code == 422
    assert client.post("/api/rooms/nope/taste/shades", json={"color": BASE}).status_code == 404


def test_suggest_route_with_rules_and_with_the_agent(client):
    app.dependency_overrides[taste_routes.palette_agent_dep] = lambda: None
    r = client.post(f"/api/rooms/{ROOM_ID}/taste/suggest", json={"color": BASE, "lang": "en"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "rules" and len(body["palettes"]) == 3
    assert body["palettes"][0]["name"] == "Tone on tone"

    a = agent(said(tool("submit_palettes", palettes=good())))
    app.dependency_overrides[taste_routes.palette_agent_dep] = lambda: a
    body = client.post(f"/api/rooms/{ROOM_ID}/taste/suggest", json={"color": BASE}).json()
    assert body["source"] == "agent" and all(BASE in p["colors"] for p in body["palettes"])


def test_suggest_writes_nothing(client):
    before = client.get(f"/api/rooms/{ROOM_ID}/taste").json()
    app.dependency_overrides[taste_routes.palette_agent_dep] = lambda: None
    client.post(f"/api/rooms/{ROOM_ID}/taste/suggest", json={"color": BASE})
    assert client.get(f"/api/rooms/{ROOM_ID}/taste").json() == before
