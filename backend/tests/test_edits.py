"""
test_edits.py

Owner: Person 4 (Space)
Purpose: Tests for the Coordinator's rule-based edits (backend/tools/edits.py) and the
/edit, /edit/confirm routes, on data/rooms/sample_room.json and the mock catalog.
"""

import json
from pathlib import Path

import pytest

from backend.schemas.room import Room
from backend.graph.guardrails import ProposedChange
from backend.tools.edits import MOCK_CATALOG, ApplyError, apply_changes, load_catalog, parse_edit, propose_edit
from backend.tools.solver.placement import solve

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"


def _product(pid, cat, w, d, h, price, tags=("modern_najdi",), room_type="bedroom"):
    return {"product_id": pid, "category": cat, "name": "", "w_cm": w, "d_cm": d, "h_cm": h,
            "price_sar": price, "room_type": room_type, "style_tags": list(tags)}


CATALOG = load_catalog(MOCK_CATALOG) + [
    _product("p_0011", "bed", 160, 205, 100, 1899),
    _product("p_0013", "bed", 90, 200, 90, 999),  # cheaper, but a single bed: never offered for a double
    _product("p_0012", "bed", 190, 215, 110, 4599, ("warm_modern",)),
]


@pytest.fixture(scope="module")
def room() -> Room:
    """The sample room as the Solver laid it out (what an edit starts from)."""
    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))
    placed = solve(raw)["room"]
    assert placed["checks"]["all_rules_pass"]
    return Room.model_validate(placed)


# ------------------------------------------------------------------ reading the request


@pytest.mark.parametrize("message, kind, category, wall", [
    ("حرّك السرير للجدار الشمالي", "move", "bed", "north"),
    ("move the bed to the window wall", "move", "bed", "window"),
    ("ابي السرير جنب الشباك", "move", "bed", "window"),
    ("شيل الأباجورة", "remove", "lighting", None),
    ("remove the lamp", "remove", "lighting", None),
    ("أضف مكتب", "add", "desk", None),
    ("سرير أرخص", "cheaper", "bed", None),
    ("أرخص", "cheaper", None, None),
    ("دولاب أكبر", "bigger", "wardrobe", None),
    ("smaller sofa", "smaller", "sofa", None),
    ("أبيها أدفى", "cozy", None, None),
    ("كبّر الممر", "space", None, None),
    ("مساحة أكبر", "space", None, None),
    ("سجادة الصلاة شيلها", "remove", "prayer_mat", None),
    ("غيّر الدولاب", "change", "wardrobe", None),
    ("ابي اغير السرير", "change", "bed", None),
    ("change the wardrobe", "change", "wardrobe", None),
    ("غير الدولاب لواحد أرخص", "cheaper", "wardrobe", None),
    ("بدّل السرير بأصغر", "smaller", "bed", None),
    ("غير مكان السرير للشباك", "move", "bed", "window"),
    # "another option" (Shaden): a different product, no direction
    ("بدّل السرير", "another", "bed", None),
    ("ابي سرير ثاني", "another", "bed", None),
    ("خيار آخر للكنبة", "another", "sofa", None),
    ("swap the sofa for another one", "another", "sofa", None),
    ("add another rug", "add", "rug", None),
    # the Swap button's sentence (frontend swapAsk), for pieces whose name holds another piece's
    ("استبدل طاولة تلفاز بقطعة أخرى", "another", "tv_unit", None),
    ("Swap the Desk chair for another one", "another", "desk_chair", None),
    ("استبدل كرسي مكتب بقطعة أخرى", "another", "desk_chair", None),
])
def test_requests_are_read(message, kind, category, wall):
    req = parse_edit(message)
    assert (req.kind, req.category, req.wall) == (kind, category, wall)


@pytest.mark.parametrize("message", ["وش الجو", "أضف", "move the bed", "hello"])
def test_unclear_requests_are_not_guessed(message):
    assert parse_edit(message) is None


def test_change_without_a_direction_asks_which_way(room):
    p = propose_edit(room, "غيّر الدولاب", CATALOG)
    assert p.kind == "change" and not p.requires_confirmation and "cheaper, bigger or smaller wardrobe" in p.reply


def test_another_option_is_the_next_bed_in_the_ranking(room):
    before = room.model_dump()
    p = propose_edit(room, "بدّل السرير", CATALOG)
    assert room.model_dump() == before  # nothing changes before confirmation
    first = p.changes[0]
    assert p.kind == "another" and p.requires_confirmation and p.all_rules_pass
    assert (first.op, first.product_id) == ("swap", "p_0001")
    assert first.new_product_id in ("p_0011", "p_0012")  # a double bed, never the single p_0013
    bed = next(i for i in p.room.items if i.category == "bed")
    assert bed.product_id == first.new_product_id and "Another bed" in p.reply


def test_another_option_stays_within_the_budget(room):
    others = sum(i.price_sar for i in room.items if i.category != "bed")
    tight = room.model_copy(update={"intake": room.intake.model_copy(update={"budget_sar": others + 2000})})
    p = propose_edit(tight, "another bed", CATALOG)
    assert all(c.new_product_id != "p_0012" for c in p.changes)  # 4599 SAR is over what is left


def test_another_option_never_swaps_the_users_own_piece(room):
    owned = room.model_copy(update={"intake": room.intake.model_copy(update={"keep_items": ["p_0001"]})})
    p = propose_edit(owned, "بدّل السرير", CATALOG)
    assert not p.requires_confirmation and "your own" in p.reply


def test_unclear_request_gets_help_and_nothing_to_confirm(room):
    p = propose_edit(room, "وش الجو", CATALOG)
    assert not p.requires_confirmation and p.changes == [] and "I can move" in p.reply


# ------------------------------------------------------------------ proposals


def test_remove_keeps_everything_else_in_place(room):
    before = room.model_dump()
    p = propose_edit(room, "شيل الأباجورة", CATALOG)
    assert room.model_dump() == before  # nothing changes before confirmation
    assert p.requires_confirmation and p.all_rules_pass and p.room.checks.all_rules_pass
    assert p.changes == [ProposedChange(op="remove", product_id="p_0007")]
    assert [i.category for i in p.room.items] == [i.category for i in room.items if i.category != "lighting"]


def test_remove_acts_on_the_picked_piece_of_two_alike(room):
    # (Shaden) items 1 and 2 are the same nightstand on both sides of the bed; a request in words
    # takes the last one, the screen 6 button names the exact one.
    from backend.tools.edits import EditRequest, propose_request

    left, right = room.items[1], room.items[2]
    assert left.product_id == right.product_id and left.x_cm != right.x_cm
    for picked, kept in ((1, right), (2, left)):
        p = propose_request(room, EditRequest(kind="remove", category="nightstand", index=picked), CATALOG)
        stands = [i for i in p.room.items if i.category == "nightstand"]
        assert p.all_rules_pass and len(stands) == 1
        assert (stands[0].x_cm, stands[0].y_cm) == (kept.x_cm, kept.y_cm)


def test_an_index_of_another_category_falls_back_to_the_category(room):
    from backend.tools.edits import EditRequest, propose_request

    p = propose_request(room, EditRequest(kind="remove", category="lighting", index=0), CATALOG)  # 0 is the bed
    assert any(i.category == "bed" for i in p.room.items)
    assert not any(i.category == "lighting" for i in p.room.items)


def test_cheaper_swaps_for_a_real_catalog_product(room):
    p = propose_edit(room, "سرير أرخص", CATALOG)
    first = p.changes[0]
    assert p.all_rules_pass and (first.op, first.product_id, first.new_product_id) == ("swap", "p_0001", "p_0011")
    bed = next(i for i in p.room.items if i.category == "bed")
    assert (bed.product_id, bed.w_cm, bed.d_cm, bed.price_sar) == ("p_0011", 160, 205, 1899)  # catalog values
    assert "saves 1400 SAR" in p.reply


def test_bigger_that_does_not_fit_is_not_proposed(room):
    p = propose_edit(room, "bigger wardrobe", CATALOG)  # the mock catalog has one wardrobe
    assert not p.requires_confirmation and "no bigger wardrobe" in p.reply


def test_owned_piece_is_never_swapped_or_removed(room):
    owned = room.model_copy(update={"intake": room.intake.model_copy(update={"keep_items": ["p_0001"]})})
    for message in ("سرير أرخص", "remove the bed"):
        p = propose_edit(owned, message, CATALOG)
        assert not p.requires_confirmation and "your own" in p.reply


def test_cozy_adds_a_rug_when_there_is_none(room):
    no_rug = room.model_copy(update={"items": [i for i in room.items if i.category != "rug"]})
    p = propose_edit(no_rug, "make it cozier", CATALOG)
    assert p.requires_confirmation and p.changes[0].op == "add"
    assert p.changes[0].product_id == "p_0006" and "rug" in p.reply


def test_move_bed_to_another_wall(room):
    p = propose_edit(room, "move the bed to the west wall", CATALOG)
    assert p.all_rules_pass
    bed = next(i for i in p.room.items if i.category == "bed")
    assert bed.rotation_deg == 270 and bed.x_cm < 120  # headboard on the west wall
    assert p.changes[0].product_id == "p_0001"


# ------------------------------------------------------------------ picking the right product


def test_cheaper_keeps_the_size_class(room):
    only_single = [p for p in CATALOG if p["product_id"] != "p_0011"]
    p = propose_edit(room, "سرير أرخص", only_single)
    assert not p.requires_confirmation and "about the same size" in p.reply  # no single bed for a double


def test_smaller_is_never_wider_or_deeper():
    from backend.tools.edits import _fits_inside

    cur = {"w_cm": 150, "d_cm": 60}
    assert not _fits_inside({"w_cm": 160, "d_cm": 55}, cur)  # less area, but wider: not smaller
    assert _fits_inside({"w_cm": 120, "d_cm": 60}, cur)
    assert not _fits_inside({"w_cm": 150, "d_cm": 60}, cur)  # same size


def test_bigger_is_never_narrower(room):
    cat = CATALOG + [_product("p_0021", "desk", 90, 60, 75, 900), _product("p_0022", "desk", 120, 60, 75, 1200)]
    with_desk = room.model_copy(update={"items": [i for i in room.items if i.category != "lighting"]})
    added = propose_edit(with_desk, "add a desk", cat)
    if not added.requires_confirmation:
        pytest.skip(added.reply)
    desk = next(i for i in added.room.items if i.category == "desk")
    p = propose_edit(added.room, "bigger desk", cat)
    if p.requires_confirmation:
        new = next(i for i in p.room.items if i.category == "desk")
        assert new.w_cm >= desk.w_cm and new.d_cm >= desk.d_cm


def test_add_picks_a_typical_size_not_the_cheapest(room):
    rugs = [_product(f"p_00{30 + k}", "rug", w, d, 1, price)
            for k, (w, d, price) in enumerate([(40, 60, 30), (160, 230, 600), (170, 240, 650), (200, 290, 900)])]
    cat = [p for p in CATALOG if p["category"] != "rug"] + rugs
    no_rug = room.model_copy(update={"items": [i for i in room.items if i.category != "rug"]})
    p = propose_edit(no_rug, "أضف زولية", cat)
    assert p.requires_confirmation and p.changes[0].product_id != "p_0030"  # not the 30 SAR door mat
    assert "cm" in p.reply


# ------------------------------------------------------------------ applying after confirm


@pytest.mark.parametrize("message", [
    "شيل الأباجورة", "سرير أرخص", "move the bed to the west wall", "كبّر الممر", "bigger bed",
])
def test_applied_changes_give_the_proposed_room(room, message):
    p = propose_edit(room, message, CATALOG)
    if not p.requires_confirmation:
        pytest.skip(p.reply)
    new = apply_changes(room, p.changes, CATALOG)
    key = lambda r: sorted((i.product_id, i.x_cm, i.y_cm, i.rotation_deg) for i in r.items)  # noqa: E731
    assert key(new) == key(p.room)
    assert new.checks.all_rules_pass == p.room.checks.all_rules_pass
    assert [(i.product_id, i.w_cm, i.price_sar) for i in new.items if i.product_id == "p_0011"] in (
        [], [("p_0011", 160, 1899)])  # sizes and prices from the catalog


def test_apply_refuses_changes_that_no_longer_fit(room):
    with pytest.raises(ApplyError):
        apply_changes(room, [ProposedChange(op="remove", product_id="p_0999")], CATALOG)
    with pytest.raises(ApplyError):
        apply_changes(room, [ProposedChange(op="add", product_id="p_0999", x_cm=10, y_cm=10, rotation_deg=0)], CATALOG)


def test_apply_never_touches_the_users_own_piece(room):
    owned = room.model_copy(update={"intake": room.intake.model_copy(update={"keep_items": ["p_0001"]})})
    with pytest.raises(ApplyError):
        apply_changes(owned, [ProposedChange(op="remove", product_id="p_0001")], CATALOG)


# ------------------------------------------------------------------ routes


@pytest.fixture
def client(room):
    pytest.importorskip("httpx")
    from backend.tests.coordinator_helpers import signed_in_client

    with signed_in_client(room) as c:
        yield c


def test_edit_then_confirm(client):
    from backend.app import store

    r = client.post("/api/rooms/room_01/edit", json={"message": "شيل الأباجورة"})
    body = r.json()
    assert r.status_code == 200 and body["requires_confirmation"]
    assert body["proposed_changes"][0] == {"op": "remove", "product_id": "p_0007"}  # docs/API.md shape
    assert any(i.category == "lighting" for i in store.get_room("room_01").items)  # not applied yet
    r = client.post("/api/rooms/room_01/edit/confirm", json={"accept": True})
    assert r.status_code == 200 and r.json()["applied"]
    saved = store.get_room("room_01")
    assert not any(i.category == "lighting" for i in saved.items) and saved.checks.all_rules_pass


def test_confirmed_edit_updates_the_total(client, monkeypatch):
    """After a confirmed edit, budget.total_sar is priced again (it was left at the old total).
    The sample room's ids are not in products.csv, so a stand-in prices it from the items."""
    from backend.app import store
    from backend.app.routes import design
    from backend.schemas.room import Budget

    class Report:
        def __init__(self, room):
            self.total = sum(i.price_sar for i in room.items)

        def to_budget(self):
            return Budget(total_sar=self.total, limit_sar=15000)

    monkeypatch.setattr(design, "budget_report", lambda room, **kw: Report(room))
    before = store.get_room("room_01").budget.total_sar
    client.post("/api/rooms/room_01/edit", json={"message": "remove the lamp"})
    r = client.post("/api/rooms/room_01/edit/confirm", json={"accept": True})
    assert r.status_code == 200 and r.json()["applied"]
    saved = store.get_room("room_01")
    assert saved.budget.total_sar == pytest.approx(sum(i.price_sar for i in saved.items))
    assert saved.budget.total_sar < before
    assert r.json()["room"]["budget"]["total_sar"] == pytest.approx(saved.budget.total_sar)


def test_declined_edit_changes_nothing(client):
    from backend.app import store

    before = store.get_room("room_01").model_dump()
    client.post("/api/rooms/room_01/edit", json={"message": "remove the lamp"})
    r = client.post("/api/rooms/room_01/edit/confirm", json={"accept": False})
    assert r.json()["applied"] is False and store.get_room("room_01").model_dump() == before


def test_a_message_without_a_change_drops_the_old_proposal(client):
    client.post("/api/rooms/room_01/edit", json={"message": "remove the lamp"})
    r = client.post("/api/rooms/room_01/edit", json={"message": "وش الجو"})
    assert r.json()["requires_confirmation"] is False
    r = client.post("/api/rooms/room_01/edit/confirm", json={"accept": True})
    assert r.status_code == 422


def test_confirm_without_a_proposal_is_an_error(client):
    r = client.post("/api/rooms/room_01/edit/confirm", json={"accept": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_request"
    r = client.post("/api/rooms/nope/edit", json={"message": "remove the lamp"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "room_not_found"


def test_item_remove_button_saves_right_away(client):
    """POST /items/{index} (Shaden): the click on the piece is the confirmation."""
    from backend.app import store

    before = store.get_room("room_01")
    kept = before.items[1]                     # the other nightstand stays where it is
    r = client.post("/api/rooms/room_01/items/2", json={"action": "remove"})
    body = r.json()
    assert r.status_code == 200 and body["applied"] is True
    saved = store.get_room("room_01")
    stands = [i for i in saved.items if i.category == "nightstand"]
    assert len(saved.items) == len(before.items) - 1 and saved.checks.all_rules_pass
    assert [(s.x_cm, s.y_cm) for s in stands] == [(kept.x_cm, kept.y_cm)]
    assert len(body["room"]["items"]) == len(saved.items)


def test_item_swap_button_changes_only_that_piece(client, monkeypatch):
    from backend.app import store
    from backend.tools import edits

    monkeypatch.setattr(edits, "load_catalog", lambda *a, **kw: CATALOG)   # small catalog: quick to solve

    before = store.get_room("room_01")
    r = client.post("/api/rooms/room_01/items/0", json={"action": "another"})
    assert r.status_code == 200
    saved = store.get_room("room_01")
    if r.json()["applied"]:
        assert saved.items[0].category == "bed" and saved.items[0].product_id != before.items[0].product_id
        assert [i.product_id for i in saved.items[1:]] == [i.product_id for i in before.items[1:]]
    else:                                      # no other bed fits: nothing changed, the reply says why
        assert saved.model_dump() == before.model_dump() and r.json()["reply"]


def test_item_button_rejects_a_missing_piece_and_other_actions(client):
    r = client.post("/api/rooms/room_01/items/99", json={"action": "remove"})
    assert r.status_code == 422
    r = client.post("/api/rooms/room_01/items/0", json={"action": "move"})
    assert r.status_code == 422
    r = client.post("/api/rooms/nope/items/0", json={"action": "remove"})
    assert r.status_code == 404


def test_products_are_picked_with_shadens_matching(room, monkeypatch):
    """The pick goes through backend/tools/matching.match (room type, size limits, ranking)."""
    from backend.tools import edits

    calls = []
    real = edits.match
    monkeypatch.setattr(edits, "match", lambda *a, **k: calls.append((a[1], k.get("max_price_sar"))) or real(*a, **k))
    p = propose_edit(room, "cheaper bed", CATALOG)
    bed = next(i for i in room.items if i.category == "bed")
    assert calls and calls[0] == ("bed", bed.price_sar - 0.01)
    assert p.room is not None  # the cheaper double bed is found and solved
    new = next(c for c in p.changes if c.op == "swap")
    assert new.new_product_id == "p_0011"


def test_a_cheaper_piece_shares_a_style(room):
    """Shaden's budget rule: a cheaper swap keeps at least one of the current piece's styles."""
    bed = next(i for i in room.items if i.category == "bed")
    tags = next(p["style_tags"] for p in CATALOG if p["product_id"] == bed.product_id)
    other = [t for t in ("japandi", "scandinavian", "classic_gulf") if t not in tags][0]
    only_other = [dict(p, style_tags=[other]) if p["product_id"] == "p_0011" else p for p in CATALOG]
    p = propose_edit(room, "cheaper bed", only_other)
    assert p.room is None or all(c.new_product_id != "p_0011" for c in p.changes)
