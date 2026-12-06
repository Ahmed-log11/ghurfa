"""
test_coordinator_agent.py

Owner: Person 4 (Space)
Purpose: Tests for the Coordinator agent with a fake Anthropic client (no API key, no tokens):
the request it sends, tool calls, the no-invented-numbers guardrail, memory per room, yes / no in
the chat, refusals, the rules fallback and the /edit route.
"""

import copy
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from backend.nodes import coordinator_agent as ca
from backend.nodes.coordinator_agent import REFUSED, CoordinatorAgent, handle_message
from backend.schemas.room import Room
from backend.tools import coordinator_tools as ct
from backend.tools.edits import MOCK_CATALOG, load_catalog
from backend.tools.solver.placement import solve

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
CATALOG = load_catalog(MOCK_CATALOG)


# ------------------------------------------------------------------------- a fake Claude


def text(t):
    return NS(type="text", text=t)


def tool(name, i=0, **args):
    return NS(type="tool_use", id=f"toolu_{name}_{i}", name=name, input=args)


def said(*blocks, stop=None):
    """One response. stop_reason follows the blocks unless given."""
    stop = stop or ("tool_use" if any(b.type == "tool_use" for b in blocks) else "end_turn")
    return NS(content=list(blocks), stop_reason=stop)


class FakeClient:
    """client.beta.messages.create(...) answers from a list; every request is kept."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.requests.append(dict(kw, messages=copy.deepcopy(kw["messages"])))
        if not self.responses:
            raise AssertionError("Claude was called more times than the test expected")
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def agent(*responses):
    return CoordinatorAgent(client=FakeClient(*responses))


def results(request):
    """The tool results sent back in the last user turn of a request."""
    return {b["tool_use_id"]: b for b in request["messages"][-1]["content"] if b["type"] == "tool_result"}


@pytest.fixture(scope="module")
def room() -> Room:
    return Room.model_validate(solve(json.loads(SAMPLE.read_text(encoding="utf-8")))["room"])


# ------------------------------------------------------------------------- the request


def test_the_request_is_cache_friendly_and_safe(room):
    a = agent(said(text("أهلًا! وش تبي تغير؟")))
    out = a.handle(room, "هلا", CATALOG)
    req = a.client.requests[0]
    assert out.used_llm and out.reply.startswith("أهلًا")
    assert req["model"] == "claude-sonnet-5-5" and req["output_config"] == {"effort": "medium"}
    assert req["cache_control"] == {"type": "ephemeral"} and "thinking" not in req
    assert req["tools"] is ct.TOOLS and req["system"] == a.system  # the same bytes every time
    facts, words = req["messages"][0]["content"]
    assert facts["text"].startswith("<room_facts>") and '"width_cm": 420' in facts["text"]
    assert words["text"] == "<user_data>\nهلا\n</user_data>"


def test_tool_schemas_are_strict():
    def strict(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False and sorted(s["required"]) == sorted(s["properties"])
            for v in s["properties"].values():
                strict(v)
        for v in s.get("anyOf", []):
            strict(v)
        if "items" in s:
            strict(s["items"])

    for t in ct.TOOLS:
        assert t["strict"] is True
        strict(t["input_schema"])


# ------------------------------------------------------------------------- tools


def test_proposes_a_change_and_answers_in_arabic(room):
    a = agent(said(tool("propose_changes", changes=[{"kind": "remove", "category": "lighting",
                                                      "wall": None, "product_id": None}])),
              said(text("جهزت لك الغرفة بدون الأباجورة، توفر 449 ريال وكل القواعد ناجحة. أعتمدها؟")))
    out = a.handle(room, "شيل اللمبة اللي بالزاوية", CATALOG)
    assert out.reply.startswith("جهزت") and out.tools == ["propose_changes"]
    assert out.proposal.requires_confirmation
    assert out.proposal.changes[0].model_dump(exclude_none=True) == {"op": "remove", "product_id": "p_0007"}
    (res,) = results(a.client.requests[1]).values()
    assert json.loads(res["content"])["difference_sar"] == -449 and "is_error" not in res


def test_several_changes_are_solved_together(room):
    t = ct.Turn(room, CATALOG)
    out, err = ct.run_tool(t, "propose_changes", {"changes": [
        {"kind": "remove", "category": "lighting", "wall": None, "product_id": None},
        {"kind": "remove", "category": "prayer_mat", "wall": None, "product_id": None}]})
    data = json.loads(out)
    assert not err and data["proposed"] and data["difference_sar"] < -449
    assert [c.op for c in t.proposal.changes][:2] == ["remove", "remove"]
    assert {i.category for i in t.proposal.room.items} >= {"bed", "wardrobe"}
    assert not {"lighting", "prayer_mat"} & {i.category for i in t.proposal.room.items}


def test_a_change_that_cannot_be_done_proposes_nothing(room):
    t = ct.Turn(room, CATALOG)
    out, _ = ct.run_tool(t, "propose_changes", {"changes": [
        {"kind": "remove", "category": "desk", "wall": None, "product_id": None}]})
    assert json.loads(out)["proposed"] is False and t.proposal is None


def test_search_finds_real_products(room):
    def search(**limits):
        args = {"category": "bed", "max_price_sar": None, "min_price_sar": None, "max_width_cm": None,
                "max_depth_cm": None, "style": None, **limits}
        return json.loads(ct.run_tool(ct.Turn(room, CATALOG), "search_catalog", args)[0])

    beds = [p for p in CATALOG if p["category"] == "bed" and p["room_type"] in ("bedroom", "both")]
    cheapest = min(p["price_sar"] for p in beds)
    out = search(max_price_sar=cheapest)
    assert out["found"] >= 1 and all(p["price_sar"] <= cheapest for p in out["products"])
    assert {p["product_id"] for p in out["products"]} <= {p["product_id"] for p in beds}
    assert search(max_price_sar=cheapest - 1)["found"] == 0


def test_answers_in_words_are_saved(room):
    a = agent(said(tool("save_answers", who=["couple"], budget_sar=20000, priorities=["storage"])),
              said(text("تمام، سجلت ميزانيتكم 20000 ريال والتخزين أول شي.")))
    out = a.handle(room, "أنا وزوجتي وميزانيتنا عشرين ألف ونبي تخزين", CATALOG)
    assert (out.intake.users, out.intake.budget_sar, out.intake.priorities) == ("couple", 20000.0, ["storage"])
    assert out.reply.startswith("تمام") and out.proposal is None


def test_bad_tool_input_goes_back_to_claude_to_fix(room):
    a = agent(said(tool("save_answers", 0, who=[], budget_sar=50, priorities=[])),  # under 1,000
              said(tool("save_answers", 1, who=[], budget_sar=5000, priorities=[])),
              said(text("Saved: 5000 SAR.")))
    out = a.handle(room, "budget is 5000", CATALOG)
    assert out.intake.budget_sar == 5000
    (bad,) = results(a.client.requests[1]).values()
    assert bad["is_error"] is True and "invalid input" in bad["content"]


def test_a_yes_to_the_waiting_change(room):
    pending = [ct.ProposedChange(op="remove", product_id="p_0007")]
    a = agent(said(tool("answer_pending", accept=True)), said(text("تم، شلناها.")))
    out = a.handle(room, "ايه تمام", CATALOG, pending)
    assert out.decision is True and out.proposal is None
    assert '"change_waiting_for_answer": [{"op": "remove"' in a.client.requests[0]["messages"][0]["content"][0]["text"]


# ------------------------------------------------------------------------- guardrails


def test_a_made_up_number_is_sent_back_once_then_fixed(room):
    a = agent(said(tool("propose_changes", changes=[{"kind": "remove", "category": "lighting",
                                                      "wall": None, "product_id": None}])),
              said(text("Done, and the walkway is now 1234 cm wide!")),
              said(text("Ready without the lamp. It saves 449 SAR. Apply it?")))
    out = a.handle(room, "remove the lamp", CATALOG)
    assert out.reply == "Ready without the lamp. It saves 449 SAR. Apply it?"
    assert "1234 cm" in a.client.requests[2]["messages"][-1]["content"][0]["text"]  # the feedback


def test_made_up_numbers_every_time_send_the_tools_own_words(room):
    a = agent(said(tool("propose_changes", changes=[{"kind": "remove", "category": "lighting",
                                                      "wall": None, "product_id": None}])),
              *[said(text(f"The walkway is now {1234 + k} cm.")) for k in range(ca.MAX_TRIES)])
    out = a.handle(room, "remove the lamp", CATALOG)
    assert "123" not in out.reply and out.reply == out.proposal.reply
    assert room.id not in a._history  # a bad turn is not remembered


def test_savings_and_the_tools_own_sentences_may_be_repeated(room):
    t = ct.Turn(room, CATALOG)
    out = json.loads(ct.run_tool(t, "propose_changes", {"changes": [
        {"kind": "cheaper", "category": "bed", "wall": None, "product_id": None}]})[0])
    allowed = CoordinatorAgent._allowed(room, t, "")
    if out["proposed"]:
        assert out["saves_sar"] == -out["difference_sar"] > 0
        assert ca.check_numbers(f"It saves {out['saves_sar']:g} SAR.", allowed).ok
    t.outputs.append({"results": ["Re-arranged the pieces: walkway 66 cm -> 93 cm."]})
    allowed = CoordinatorAgent._allowed(room, t, "")
    assert ca.check_numbers("The walkway goes from 66 cm to 93 cm.", allowed).ok
    assert not ca.check_numbers("The walkway goes to 1234 cm.", allowed).ok


def test_the_users_own_numbers_may_be_repeated(room):
    a = agent(said(text("A bed under 2000 SAR? Let me look.")))
    assert a.handle(room, "any bed under 2000 SAR?", CATALOG).reply.startswith("A bed under 2000")


def test_a_refusal_is_not_shown_as_a_change(room):
    a = agent(said(text(""), stop="refusal"))
    out = a.handle(room, "something off topic", CATALOG)
    assert out.reply == REFUSED and out.proposal is None and room.id not in a._history


def test_too_many_tool_rounds_stop(room):
    a = agent(*[said(tool("get_room", k)) for k in range(ca.MAX_ROUNDS + ca.MAX_TRIES)])
    out = a.handle(room, "?", CATALOG)
    assert len(a.client.requests) == ca.MAX_ROUNDS + ca.MAX_TRIES and out.reply.startswith("Sorry")


# ------------------------------------------------------------------------- memory


def test_remembers_the_conversation_per_room(room):
    first = said(text("هلا! وش تبي؟"))
    a = agent(first, said(text("أكيد.")))
    a.handle(room, "هلا", CATALOG)
    a.handle(room, "طيب", CATALOG)
    msgs = a.client.requests[1]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[1]["content"] == first.content  # stored exactly as it came back (thinking kept)
    other = room.model_copy(update={"id": "room_02"})
    a.client.responses.append(said(text("هلا")))
    a.handle(other, "هلا", CATALOG)
    assert len(a.client.requests[2]["messages"]) == 1  # another room starts fresh


def test_a_long_conversation_starts_again(room, monkeypatch):
    monkeypatch.setattr(ca, "MAX_TURNS", 2)
    a = agent(*[said(text("ok")) for _ in range(3)])
    for _ in range(3):
        a.handle(room, "hi", CATALOG)
    assert [len(r["messages"]) for r in a.client.requests] == [1, 3, 1]


# ------------------------------------------------------------------------- without Claude


def test_an_api_error_falls_back_to_the_rules(room):
    a = agent(RuntimeError("overloaded"))
    out = handle_message(room, "شيل الأباجورة", a, CATALOG)
    assert not out.used_llm and out.proposal.requires_confirmation


def test_without_claude_the_rules_answer(room):
    out = handle_message(room, "شيل الأباجورة", catalog=CATALOG)
    assert not out.used_llm and out.proposal.requires_confirmation
    out = handle_message(room, "ميزانيتي ٢٠ ألف", catalog=CATALOG)
    assert out.intake.budget_sar == 20000 and out.proposal is None
    pending = [ct.ProposedChange(op="remove", product_id="p_0007")]
    assert handle_message(room, "نعم", catalog=CATALOG, pending=pending).decision is True
    assert handle_message(room, "لا", catalog=CATALOG, pending=pending).decision is False


@pytest.mark.parametrize("message, says", [
    ("كم أضيق ممر بالغرفة الحين؟", "narrowest walkway is"),
    ("وش عندكم دواليب تحت ٢٠٠٠ ريال؟", "under 2000 SAR"),
    ("any cheap rugs under 500?", "under 500 SAR"),
    ("كم المجموع؟", "come to"),
])
def test_without_claude_a_question_is_answered_never_saved_or_changed(room, message, says):
    out = handle_message(room, message, catalog=CATALOG)
    assert says in out.reply and out.intake is None and out.proposal is None


def test_without_claude_a_request_phrased_as_a_question_is_still_a_request(room):
    out = handle_message(room, "ممكن تشيل الأباجورة؟", catalog=CATALOG)
    assert out.proposal.requires_confirmation


def test_without_claude_who_and_budget_make_it_intake_even_with_cozy(room):
    out = handle_message(room, "Just me, budget is 9000 SAR, and I want it cozy", catalog=CATALOG)
    assert out.proposal is None and (out.intake.users, out.intake.budget_sar) == ("me", 9000.0)
    assert out.intake.priorities == ["cozy"]


@pytest.mark.parametrize("message, answer", [
    ("لا خلاص", False), ("no thanks", False), ("ما ابي", False), ("ايه تمام", True), ("ok", True),
    ("طيب شيل اللمبة", None),  # a new request, not an answer
])
def test_without_claude_longer_yes_and_no(room, message, answer):
    pending = [ct.ProposedChange(op="remove", product_id="p_0007")]
    assert handle_message(room, message, catalog=CATALOG, pending=pending).decision is answer


def test_change_the_wardrobe_is_a_question_not_an_intake_answer(room):
    out = handle_message(room, "غير الدولاب", catalog=CATALOG)
    assert out.intake is None and out.proposal.kind == "change" and "cheaper" in out.reply


def test_the_key_is_read_from_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nANTHROPIC_API_KEY='sk-test-123'\nOTHER_SECRET=x\nCOORDINATOR_EFFORT=\n",
                   encoding="utf-8")
    for k in ("ANTHROPIC_API_KEY", "OTHER_SECRET", "COORDINATOR_EFFORT"):
        monkeypatch.delenv(k, raising=False)
    ca.load_env(env)
    import os
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-test-123"  # quotes removed
    assert "OTHER_SECRET" not in os.environ and "COORDINATOR_EFFORT" not in os.environ  # only ours, never empty
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-docker")
    ca.load_env(env)
    assert os.environ["ANTHROPIC_API_KEY"] == "from-docker"  # a real environment variable wins


def test_no_key_no_claude(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ca.get_llm() is None


# ------------------------------------------------------------------------- POST /rooms/{id}/edit


def test_edit_route_proposes_then_a_yes_in_the_chat_applies_it(room, monkeypatch):
    pytest.importorskip("httpx")
    from backend.app import store
    from backend.app.routes import design
    from backend.tests.coordinator_helpers import signed_in_client

    a = agent(said(tool("propose_changes", changes=[{"kind": "remove", "category": "lighting",
                                                      "wall": None, "product_id": None}])),
              said(text("جاهز بدون الأباجورة. أعتمده؟")),
              said(tool("answer_pending", accept=True)),
              said(text("تم.")))
    monkeypatch.setattr(design, "get_llm", lambda: a)
    with signed_in_client(room) as client:
        r = client.post("/api/rooms/room_01/edit", json={"message": "شيل اللمبة"}).json()
        assert r["reply"] == "جاهز بدون الأباجورة. أعتمده؟" and r["requires_confirmation"]
        assert r["proposed_changes"][0] == {"op": "remove", "product_id": "p_0007"}
        r = client.post("/api/rooms/room_01/edit", json={"message": "ايه"}).json()
        assert r == {"reply": "تم.", "proposed_changes": [], "requires_confirmation": False, "applied": True}
        assert design.gate.pending("room_01") is None
        assert "lighting" not in {i.category for i in store.get_room("room_01").items}
