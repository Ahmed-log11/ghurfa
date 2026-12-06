"""
test_conflict_agent.py

Owner: Person 4 (Space)
Purpose: Tests for the Coordinator agent on screen 5 (pieces that do not fit), with a fake Anthropic
client (no API key, no tokens): the request it sends, the tools, what it may ask the Stylist for,
the no-invented-numbers guardrail, the rules fallback, and the Solver node using its plan.
"""

import json
from pathlib import Path

import pytest

from backend.graph.state import initial_state
from backend.nodes import conflict_agent as fa
from backend.nodes import solver as solver_node
from backend.nodes.conflict_agent import ConflictAgent, resolve_conflicts, with_rules
from backend.nodes.coordinator import conflict_lines
from backend.schemas.room import Room
from backend.tests.test_coordinator_agent import FakeClient, results, said, text, tool
from backend.tools import conflict_tools as ft
from backend.tools.conflict_tools import ConflictTurn
from backend.tools.edits import load_catalog
from backend.tools.solver.placement import FitRequest, solve

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
CATALOG = load_catalog()


@pytest.fixture(scope="module")
def solved() -> dict:
    return solve(json.loads(SAMPLE.read_text(encoding="utf-8")))["room"]


@pytest.fixture(scope="module")
def room(solved) -> Room:
    return Room.model_validate(solved)


def wardrobe_index(room):
    return next(i for i, it in enumerate(room.items) if it.category == "wardrobe")


def bed_index(room):
    return next(i for i, it in enumerate(room.items) if it.category == "bed")


@pytest.fixture
def requests_(room):
    """The Solver says the wardrobe does not fit: at most 110 x 60 cm is free."""
    w = room.items[wardrobe_index(room)]
    return [FitRequest(item_index=wardrobe_index(room), category="wardrobe", max_w_cm=110.0, max_d_cm=60.0,
                       message="need a wardrobe under 110 cm wide", product_id=w.product_id,
                       current_w_cm=w.w_cm, current_d_cm=w.d_cm, space_options=[(110.0, 60.0)])]


def turn(room, solved, reqs):
    return ConflictTurn(room, solved, reqs, CATALOG)


def agent(*responses):
    return ConflictAgent(client=FakeClient(*responses))


# ------------------------------------------------------------------------- the request


def test_the_request_is_cache_friendly_and_has_the_facts(room, solved, requests_):
    a = agent(said(tool("decide", asks=[{"item_index": wardrobe_index(room), "size_from": "solver_space"}],
                        say=["الدولاب ما يركب، طلبت من الستايلست واحد أصغر."])))
    plan = resolve_conflicts(room, solved, requests_, a, CATALOG)
    req = a.client.requests[0]
    assert req["tools"] == ft.TOOLS and req["system"] == a.system and req["cache_control"] == {"type": "ephemeral"}
    assert "thinking" not in req and req["output_config"] == {"effort": fa.EFFORT}
    facts = req["messages"][0]["content"][0]["text"]
    assert facts.startswith("<conflict_facts>") and '"does_not_fit"' in facts and '"priorities"' in facts
    assert plan.used_llm and plan.requests == [requests_[0].as_dict()]
    assert plan.lines == ["الدولاب ما يركب، طلبت من الستايلست واحد أصغر."]


def test_tool_schemas_are_strict():
    def strict(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False and sorted(s["required"]) == sorted(s["properties"])
            for v in s["properties"].values():
                strict(v)
        if "items" in s:
            strict(s["items"])

    for t in ft.TOOLS:
        assert t["strict"] is True
        strict(t["input_schema"])


# ------------------------------------------------------------------------- tools


def test_catalog_fits_lists_real_small_products(room, solved, requests_):
    t = turn(room, solved, requests_)
    out = json.loads(ft.run_tool(t, "catalog_fits", {"category": "wardrobe", "max_w_cm": 110, "max_d_cm": 60})[0])
    assert out["fit"] >= 1 and out["of"] >= out["fit"]
    ids = {p["product_id"]: p for p in CATALOG}
    for p in out["smallest"]:
        real = ids[p["product_id"]]
        assert (p["w_cm"], p["d_cm"], p["price_sar"]) == (real["w_cm"], real["d_cm"], real["price_sar"])
        assert real["w_cm"] <= 110 and real["d_cm"] <= 60


def test_a_tested_product_becomes_the_stylists_size(room, solved, requests_):
    """Make room by shrinking another piece: only with a product that passed try_swap."""
    t = turn(room, solved, requests_)
    b = bed_index(room)
    _, err = ft.run_tool(t, "decide", {"asks": [{"item_index": b, "size_from": "tested_product"}], "say": ["x"]})
    assert err  # nothing was tested yet
    cur = room.items[b]
    pid = max((p for p in CATALOG if p["category"] == "bed" and p["product_id"] != cur.product_id
               and p["w_cm"] <= cur.w_cm and p["d_cm"] <= cur.d_cm and p["room_type"] != "majlis"),
              key=lambda p: (p["w_cm"], p["d_cm"]))["product_id"]  # a slightly smaller real bed
    out = json.loads(ft.run_tool(t, "try_swap", {"item_index": b, "product_id": pid})[0])
    assert out["all_rules_pass"] is True
    _, err = ft.run_tool(t, "decide", {"asks": [{"item_index": b, "size_from": "tested_product"}],
                                       "say": ["A smaller bed makes room for the wardrobe."]})
    assert not err
    req = t.plan.requests[0]
    p = next(p for p in CATALOG if p["product_id"] == pid)
    assert (req["item_index"], req["category"], req["max_w_cm"], req["max_d_cm"]) == (b, "bed", p["w_cm"], p["d_cm"])


def test_solver_space_only_for_a_piece_that_does_not_fit(room, solved, requests_):
    t = turn(room, solved, requests_)
    text_, err = ft.run_tool(t, "decide", {"asks": [{"item_index": bed_index(room), "size_from": "solver_space"}],
                                           "say": ["x"]})
    assert err and "no free space" in text_ and t.plan is None


def test_the_users_own_piece_is_never_touched(room, solved, requests_):
    owned = room.model_copy(update={"intake": room.intake.model_copy(
        update={"keep_items": [room.items[bed_index(room)].product_id]})})
    t = turn(owned, solved, requests_)
    for name, args in (("try_without", {"item_index": bed_index(room)}),
                       ("try_swap", {"item_index": bed_index(room), "product_id": "p_0001"})):
        text_, err = ft.run_tool(t, name, args)
        assert err and "user's own" in text_
    assert t.solves == 0


def test_what_ifs_are_limited(room, solved, requests_, monkeypatch):
    monkeypatch.setattr(ft, "solve", lambda *a, **k: {"room": {"checks": {"all_rules_pass": False, "failed": ["x"]}}})
    t = turn(room, solved, requests_)
    for _ in range(ft.MAX_SOLVES):
        assert not ft.run_tool(t, "try_without", {"item_index": 1})[1]
    text_, err = ft.run_tool(t, "try_without", {"item_index": 1})
    assert err and "decide now" in text_


def test_try_without_says_what_leaving_a_piece_out_saves(room, solved, requests_):
    t = turn(room, solved, requests_)
    i = next(i for i, it in enumerate(room.items) if it.category == "lighting")
    out = json.loads(ft.run_tool(t, "try_without", {"item_index": i})[0])
    assert out["all_rules_pass"] is True and out["saves_sar"] == room.items[i].price_sar
    assert i in t.dropped_ok


# ------------------------------------------------------------------------- the guardrail


def test_a_made_up_number_goes_back_then_is_fixed(room, solved, requests_):
    w = wardrobe_index(room)
    a = agent(said(tool("decide", 0, asks=[{"item_index": w, "size_from": "solver_space"}],
                        say=["Asking for a wardrobe under 9997 cm."])),
              said(tool("decide", 1, asks=[{"item_index": w, "size_from": "solver_space"}],
                        say=["Asking for a wardrobe under 110 cm."])))
    plan = resolve_conflicts(room, solved, requests_, a, CATALOG)
    sent = results(a.client.requests[1])["toolu_decide_0"]
    assert sent["is_error"] and "9997" in sent["content"]
    assert plan.used_llm and plan.lines == ["Asking for a wardrobe under 110 cm."]


def test_made_up_numbers_every_time_use_the_rules(room, solved, requests_):
    w = wardrobe_index(room)
    bad = [said(tool("decide", k, asks=[{"item_index": w, "size_from": "solver_space"}], say=["Under 9999 cm."]))
           for k in range(fa.MAX_TRIES)]
    plan = resolve_conflicts(room, solved, requests_, agent(*bad), CATALOG)
    assert not plan.used_llm and plan == with_rules(room, requests_, CATALOG)


# ------------------------------------------------------------------------- without Claude


def test_without_claude_the_rules_decide_as_before(room, solved, requests_):
    plan = resolve_conflicts(room, solved, requests_, None, CATALOG)
    assert plan.requests == [r.as_dict() for r in requests_]
    assert plan.lines == conflict_lines(room, requests_, CATALOG) and not plan.used_llm


@pytest.mark.parametrize("response", [
    RuntimeError("API down"),
    said(text("I think the wardrobe is too big.")),       # no decision
    said(text("no"), stop="refusal"),
])
def test_no_decision_uses_the_rules(room, solved, requests_, response):
    plan = resolve_conflicts(room, solved, requests_, agent(response), CATALOG)
    assert plan == with_rules(room, requests_, CATALOG)


def test_nothing_to_resolve_calls_nobody(room, solved):
    a = agent()
    assert resolve_conflicts(room, solved, [], a, CATALOG).requests == []
    assert a.client.requests == []


# ------------------------------------------------------------------------- the Solver node


def test_the_solver_node_sends_the_coordinators_plan(room, requests_, monkeypatch):
    failed = room.model_dump(by_alias=True)
    rules = [{**r, "pass": r["id"] != "walkway_min_60" and r["pass"]} for r in failed["checks"]["rules"]]
    failed["checks"] = {**failed["checks"], "rules": rules, "all_rules_pass": False, "failed": ["walkway_min_60"]}
    monkeypatch.setattr(solver_node, "_best_layout", lambda r: {"room": failed, "fit_requests": requests_})
    w = wardrobe_index(room)
    a = agent(said(tool("decide", asks=[{"item_index": w, "size_from": "solver_space"}],
                        say=["التخزين أهم شي عندك، فطلبت دولاب أصغر بدل ما أشيله."])))
    monkeypatch.setattr(fa, "get_llm", lambda: a)
    state = {**initial_state(room), "fit_requests": []}
    out = solver_node.solver(state)
    said_ = [(e.label, e.text) for e in out["events"]]
    assert ("Coordinator", "التخزين أهم شي عندك، فطلبت دولاب أصغر بدل ما أشيله.") in said_
    assert out["fit_requests"] == [requests_[0].as_dict()]


def test_the_same_pieces_again_do_not_ask_claude_again(room, requests_, monkeypatch):
    """The graph comes back with the same pieces: the earlier plan is reused, no new tokens."""
    failed = room.model_dump(by_alias=True)
    rules = [{**r, "pass": r["id"] != "walkway_min_60" and r["pass"]} for r in failed["checks"]["rules"]]
    failed["checks"] = {**failed["checks"], "rules": rules, "all_rules_pass": False, "failed": ["walkway_min_60"]}
    monkeypatch.setattr(solver_node, "_best_layout", lambda r: {"room": failed, "fit_requests": requests_})
    monkeypatch.setattr(solver_node, "_cache", type(solver_node._cache)())
    w = wardrobe_index(room)
    a = agent(said(tool("decide", asks=[{"item_index": w, "size_from": "solver_space"}],
                        say=["طلبت دولاب أصغر."])))
    monkeypatch.setattr(fa, "get_llm", lambda: a)
    first = solver_node.solver({**initial_state(room), "fit_requests": []})
    again = solver_node.solver({**initial_state(room), "events": first["events"], "fit_requests": []})
    assert len(a.client.requests) == 1
    assert again["fit_requests"] == first["fit_requests"] == [requests_[0].as_dict()]


# ------------------------------------------------------------------------- the catalog check


def test_catalog_fits_uses_shadens_matching(room, solved, requests_, monkeypatch):
    """The products come from backend/tools/matching.match (through edits._ranked)."""
    import backend.tools.edits as edits

    seen = []
    real = edits.match
    monkeypatch.setattr(edits, "match", lambda *a, **k: seen.append(a[1]) or real(*a, **k))
    out = json.loads(ft.run_tool(turn(room, solved, requests_), "catalog_fits",
                                 {"category": "wardrobe", "max_w_cm": 110, "max_d_cm": 60})[0])
    assert seen == ["wardrobe"]
    assert out["fit"] <= out["of"] and all(p["w_cm"] <= 110 and p["d_cm"] <= 60 for p in out["smallest"])


def test_catalog_fits_refuses_an_unknown_category(room, solved, requests_):
    text_, err = ft.run_tool(turn(room, solved, requests_), "catalog_fits",
                             {"category": "spaceship", "max_w_cm": 100, "max_d_cm": 50})
    assert err and "unknown category" in text_
