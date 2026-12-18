"""Payment split, demo payment acknowledgements, paying on behalf of a friend,
the order gate, and member permissions (leave / archive / delete).

Every rule here is enforced by the backend; the frontend only mirrors it.
No money moves and no real order is placed: demo squads use the sample
restaurants, and the Swiggy checkout test uses a mocked MCP layer.
"""
import threading

import pytest

from sqlalchemy import func, select

from app.models import (ActivityEvent, MemberContribution, Order, PaymentAuditEvent, PaymentTransaction, Squad,
                        SquadMember)
from tests.conftest import login
from tests.test_pay_first_and_groups import _ack, _add, _payments, _place, _row, _squad_with


@pytest.fixture()
def users(client, demo_users):
    regular = [u for u in demo_users if not u["isAdmin"]]
    return {"ids": [u["id"] for u in regular], "h": [login(client, u["id"]) for u in regular]}


def _locked_squad(client, users, n=4):
    """n members each add a different dish; the organizer locks the cart."""
    sq, hs, ids, plain = _squad_with(client, users, n)
    sid = sq["id"]
    for i, h in enumerate(hs):
        _add(client, sid, h, plain[i % len(plain)], qty=1 + (i % 2))
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[0]).status_code == 200
    return sid, hs, ids


def _activity(client, sid, h):
    return [a["message"] for a in client.get(f"/api/squads/{sid}/activity", headers=h).json()]


# ------------------------------------------------------------ the split


def test_complete_split_is_shown_from_the_locked_snapshot_before_anyone_pays(client, users):
    sid, hs, ids = _locked_squad(client, users, 4)
    d = _payments(client, sid, hs[2])
    bill = d["bill"]
    assert d["demo"] is True and d["canConfirm"] is True and d["billId"] == bill["snapshotId"]
    # every member owes their exact, allocated share; shares add up to the total to the paisa
    assert len(d["members"]) == 4 and {m["userId"] for m in d["members"]} == set(ids)
    assert sum(m["amountDue"] for m in d["members"]) == d["total"] == bill["total"]
    for m in d["members"]:
        alloc = next(a for a in bill["members"] if a["userId"] == m["userId"])
        assert m["amountDue"] == alloc["total"] == m["items"] + m["charges"] - m["discount"]
        assert m["ownItems"] + m["sharedItems"] == m["items"]
        assert m["status"] == "pending" and m["covered"] == 0 and m["remaining"] == m["amountDue"]
    # the bill itemises food, charges and discount
    ch = bill["charges"]
    assert bill["itemTotal"] + sum(ch.values()) - bill["discount"] == bill["total"]
    assert bill["lines"] and all("amount_paise" in ln for ln in bill["lines"])
    assert d["members"][0]["userId"] == ids[2]                      # the viewer's own share comes first
    s = d["summary"]
    assert (s["paidCount"], s["pendingCount"], s["memberCount"], s["covered"], s["remaining"]) == (0, 4, 4, 0, d["total"])
    # the editable cart is closed: the split can't change under anyone
    assert client.post(f"/api/squads/{sid}/cart", headers=hs[1], json={"item_id": "x"}).status_code in (404, 409, 422)


def test_shared_item_split_is_explained_per_member(client, users):
    from tests.test_pay_first_and_groups import _share

    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    _share(client, sid, hs, ids, plain[0])
    _add(client, sid, hs[1], plain[1])
    client.post(f"/api/squads/{sid}/lock", headers=hs[0])
    d = _payments(client, sid, hs[0])
    for m in d["members"]:
        shared = [ln for ln in m["lines"] if ln["shared"]]
        assert len(shared) == 1 and m["sharedItems"] == shared[0]["amount_paise"]
    assert sum(m["sharedItems"] for m in d["members"]) == next(ln for ln in d["bill"]["lines"] if ln["shared"])["amount_paise"]
    assert sum(m["amountDue"] for m in d["members"]) == d["total"]


# ------------------------------------------------------------ own payment


def test_confirming_own_share_marks_only_that_member_paid(client, users):
    sid, hs, ids = _locked_squad(client, users, 4)
    d = _payments(client, sid, hs[1])
    mine = _row(d, ids[1])
    assert _ack(client, sid, hs[1], [(ids[1], mine["remaining"] - 1)]).status_code == 200  # partial own payment
    assert _row(_payments(client, sid, hs[1]), ids[1])["status"] == "partial"
    assert _ack(client, sid, hs[1], [(ids[1], 1)]).status_code == 200
    d = _payments(client, sid, hs[3])
    assert _row(d, ids[1])["status"] == "paid" and _row(d, ids[1])["remaining"] == 0
    assert all(_row(d, u)["status"] == "pending" for u in (ids[0], ids[2], ids[3]))
    assert d["summary"]["paidCount"] == 1 and d["summary"]["pendingCount"] == 3
    assert d["summary"]["covered"] == mine["amountDue"]
    # can't confirm twice, can't overpay, can't pay a zero amount
    assert _ack(client, sid, hs[1], [(ids[1], 1)]).status_code == 409
    assert _ack(client, sid, hs[2], [(ids[2], _row(d, ids[2])["amountDue"] + 1)]).status_code == 409
    assert _ack(client, sid, hs[2], [(ids[2], 0)]).status_code == 422
    # the gate holds: one share covered is not enough
    r = _place(client, sid, hs[0])
    assert r.status_code == 409 and "1 of 4 members" in r.json()["detail"]
    # payment records are the backend's, so they survive a refresh and a fresh sign-in
    again = _payments(client, sid, login(client, ids[1]))
    assert _row(again, ids[1])["status"] == "paid" and again["summary"]["paidCount"] == 1


# ------------------------------------------------------------ on behalf


def test_paying_on_behalf_records_payer_and_beneficiary_separately(client, users, db):
    sid, hs, ids = _locked_squad(client, users, 4)
    rahul, priya = ids[1], ids[2]
    d = _payments(client, sid, hs[1])
    own, hers = _row(d, rahul)["remaining"], _row(d, priya)["remaining"]
    # one confirmation covers Rahul's own share AND Priya's share
    r = _ack(client, sid, hs[1], [(rahul, own), (priya, hers)])
    assert r.status_code == 200
    d = r.json()
    assert _row(d, rahul)["status"] == "paid"
    p = _row(d, priya)
    assert p["status"] == "on_behalf" and p["remaining"] == 0
    assert [(c["payerId"], c["amount"], c["kind"]) for c in p["coveredBy"]] == [(rahul, hers, "on_behalf")]
    assert p["coveredBy"][0]["method"] == "Demo acknowledgement"
    # stored separately: beneficiary (user_id) vs payer (payer_id), type, method, time, bill
    t = db.scalar(select(PaymentTransaction).where(PaymentTransaction.squad_id == sid, PaymentTransaction.user_id == priya))
    assert (t.user_id, t.payer_id, t.kind, t.method, t.status, t.amount_paise) == (priya, rahul, "on_behalf", "demo_ack", "confirmed", hers)
    assert t.created_at and t.bill_id == d["billId"]
    audit = db.scalar(select(PaymentAuditEvent).where(PaymentAuditEvent.transaction_id == t.id))
    assert (audit.action, audit.actor_id, audit.member_id) == ("covered_on_behalf", rahul, priya)
    # the activity feed names the payer and the beneficiary
    msgs = _activity(client, sid, hs[3])
    names = {m["userId"]: m["name"] for m in d["members"]}
    assert any(f"{names[rahul]} covered" in m and f"on behalf of {names[priya]}" in m for m in msgs)
    assert any(f"{names[priya]}'s share is now fully covered" in m for m in msgs)
    assert any("2 of 4 members have paid" in m for m in msgs)
    # Priya can't pay her already-covered share again
    assert _ack(client, sid, hs[2], [(priya, 1)]).status_code == 409


def test_partial_coverage_by_several_members_and_no_overpayment(client, users):
    sid, hs, ids = _locked_squad(client, users, 4)
    priya = ids[2]
    share = _row(_payments(client, sid, hs[0]), priya)["amountDue"]
    first = share // 3
    assert _ack(client, sid, hs[1], [(priya, first)]).status_code == 200            # Rahul covers part
    p = _row(_payments(client, sid, hs[2]), priya)
    assert p["status"] == "partial" and (p["covered"], p["remaining"]) == (first, share - first)  # never "paid"
    r = _ack(client, sid, hs[3], [(priya, share)])                                    # more than what's left
    assert r.status_code == 409 and "still outstanding" in r.json()["detail"]
    assert _ack(client, sid, hs[3], [(priya, share - first)]).status_code == 200     # Geetanjali covers the rest
    p = _row(_payments(client, sid, hs[2]), priya)
    assert p["status"] == "on_behalf" and p["remaining"] == 0
    assert sorted(c["payerId"] for c in p["coveredBy"]) == sorted([ids[1], ids[3]])
    assert sum(c["amount"] for c in p["coveredBy"]) == share


def test_all_or_nothing_when_one_cover_is_invalid(client, users):
    sid, hs, ids = _locked_squad(client, users, 3)
    d = _payments(client, sid, hs[1])
    r = _ack(client, sid, hs[1], [(ids[1], _row(d, ids[1])["remaining"]), (ids[2], _row(d, ids[2])["remaining"] + 100)])
    assert r.status_code == 409
    after = _payments(client, sid, hs[1])
    assert after["summary"]["covered"] == 0                                          # Rahul's own part wasn't kept
    assert _ack(client, sid, hs[1], [(ids[1], 100), (ids[1], 100)]).status_code == 422  # same member twice
    assert _ack(client, sid, users["h"][4] if len(users["h"]) > 4 else login(client, users["ids"][-1]),
                [(ids[1], 100)], d["billId"]).status_code == 404                     # not a member


def test_two_members_covering_the_same_balance_at_once_cannot_overpay(client, users, db):
    sid, hs, ids = _locked_squad(client, users, 4)
    target = ids[3]
    d = _payments(client, sid, hs[0])
    share, bill = _row(d, target)["remaining"], d["billId"]
    barrier = threading.Barrier(2)
    codes: list[int] = []

    def cover(h):
        barrier.wait()
        codes.append(_ack(client, sid, h, [(target, share)], bill).status_code)

    threads = [threading.Thread(target=cover, args=(h,)) for h in (hs[1], hs[2])]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409]
    db.expire_all()
    c = db.scalar(select(MemberContribution).where(MemberContribution.squad_id == sid, MemberContribution.user_id == target))
    assert c.amount_paid_paise == c.amount_due_paise == share
    n = db.scalar(select(func.count()).select_from(PaymentTransaction).where(
        PaymentTransaction.contribution_id == c.id, PaymentTransaction.status == "confirmed"))
    assert n == 1                                                                    # no duplicate payment record


# ------------------------------------------------------------ order gate


def test_order_blocked_until_every_share_is_covered_then_placed_once(client, users, db):
    sid, hs, ids = _locked_squad(client, users, 4)
    d = _payments(client, sid, hs[0])
    for h, uid in zip(hs[:3], ids[:3]):
        assert _ack(client, sid, h, [(uid, _row(d, uid)["remaining"])]).status_code == 200
    r = _place(client, sid, hs[0])
    assert r.status_code == 409
    assert "3 of 4 members have confirmed their contributions" in r.json()["detail"]
    assert client.get(f"/api/squads/{sid}", headers=hs[0]).json()["phase"] == "CONTRIBUTIONS_PENDING"
    # a friend covers the last share; the squad is fully settled
    assert _ack(client, sid, hs[1], [(ids[3], _row(d, ids[3])["remaining"])]).status_code == 200
    s = _payments(client, sid, hs[3])["summary"]
    assert s["ready"] is True and s["remaining"] == 0 and s["covered"] == s["total"]
    assert client.get(f"/api/squads/{sid}", headers=hs[0]).json()["phase"] == "CHECKOUT_READY"
    assert any("All squad contributions have been covered" in m for m in _activity(client, sid, hs[2]))
    # the organizer still has to confirm explicitly; members can't place it
    assert client.post(f"/api/squads/{sid}/checkout/demo/place", headers=hs[0],
                       json={"choice_key": "demo_upi", "confirm": False}).status_code == 428
    assert _place(client, sid, hs[1]).status_code == 403
    assert _place(client, sid, hs[0]).status_code == 200
    assert _place(client, sid, hs[0]).status_code == 409                             # duplicate click
    assert db.scalar(select(func.count()).select_from(Order).where(Order.squad_id == sid)) == 1
    assert _ack(client, sid, hs[1], [(ids[1], 1)]).status_code == 409                # nothing changes after ordering


def test_changing_the_locked_cart_voids_confirmations(client, users, db):
    sid, hs, ids = _locked_squad(client, users, 3)
    d = _payments(client, sid, hs[0])
    old_bill = d["billId"]
    assert _ack(client, sid, hs[1], [(ids[1], _row(d, ids[1])["remaining"]), (ids[2], 100)]).status_code == 200
    assert client.post(f"/api/squads/{sid}/unlock", headers=hs[0]).status_code == 200
    assert _ack(client, sid, hs[2], [(ids[2], 100)], old_bill).status_code == 409   # not locked any more
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[0]).status_code == 200
    d = _payments(client, sid, hs[0])
    assert d["billId"] != old_bill
    assert all(m["status"] == "pending" and m["covered"] == 0 for m in d["members"])  # fresh confirmation needed
    assert _ack(client, sid, hs[1], [(ids[1], 100)], old_bill).status_code == 409   # stale bill refused
    voided = db.scalars(select(PaymentTransaction).where(PaymentTransaction.squad_id == sid)).all()
    assert voided and all(t.status == "voided" for t in voided)                       # kept, not deleted
    assert db.scalar(select(func.count()).select_from(PaymentAuditEvent).where(
        PaymentAuditEvent.squad_id == sid, PaymentAuditEvent.action == "voided")) == 2


def test_swiggy_checkout_is_gated_and_places_one_order(client, users, db, monkeypatch):
    """Swiggy path with a mocked MCP layer: nothing reaches Swiggy."""
    from app.api import squads as api_squads
    from app.integrations.swiggy_mcp import payment_service
    from app.services import squads as svc

    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    for h, it in zip(hs, plain):
        _add(client, sid, h, it)
    squad = db.get(Squad, sid)
    squad.restaurant_source, squad.swiggy_address_id = "swiggy", "addr-test"
    db.commit()
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[0]).status_code == 200
    assert _payments(client, sid, hs[1])["billId"] is None                             # no split until Swiggy's bill
    db.expire_all()
    squad = db.get(Squad, sid)
    items = svc.cart_items(db, squad)
    cart = {"items": [{"menuItemId": str(i.item_ref), "total": i.unit_price_paise * i.quantity} for i in items],
            "pricing": {"toPay": sum(i.unit_price_paise * i.quantity for i in items) + 6000,
                        "taxesAndCharges": 2000, "deliveryCharge": 4000},
            "coupon": {"applied": False, "discount": 0}}
    snap = svc.compute_actual(db, squad, cart, [])
    assert client.post(f"/api/squads/{sid}/bill/{snap.id}/approve", headers=hs[0]).status_code == 200
    d = _payments(client, sid, hs[1])
    assert d["total"] == cart["pricing"]["toPay"] == sum(m["amountDue"] for m in d["members"])

    calls: list[int] = []

    async def fake_place(db_, tools, *, order, address_id, choice_key, expected_total_paise, note):
        calls.append(order.id)
        order.status, order.swiggy_order_id, order.total_paise = "placed", "TEST-1", expected_total_paise
        db_.commit()
        return order

    monkeypatch.setattr(api_squads, "swiggy_tools", lambda db_, user: object())
    monkeypatch.setattr(payment_service, "place_order", fake_place)
    body = {"choice_key": "upi", "confirm": True, "expected_total": d["total"]}
    r = client.post(f"/api/squads/{sid}/swiggy/place", headers=hs[0], json=body)
    assert r.status_code == 409 and "0 of 3" in r.json()["detail"] and calls == []    # gate before Swiggy
    for h, uid in zip(hs, ids):
        assert _ack(client, sid, h, [(uid, _row(d, uid)["remaining"])]).status_code == 200
    assert client.post(f"/api/squads/{sid}/swiggy/place", headers=hs[0], json=body | {"confirm": False}).status_code == 428
    assert client.post(f"/api/squads/{sid}/swiggy/place", headers=hs[0], json=body).status_code == 200
    assert client.post(f"/api/squads/{sid}/swiggy/place", headers=hs[0], json=body).status_code == 409
    assert len(calls) == 1                                                              # exactly one order


# ------------------------------------------------------------ leave / archive / delete


def test_member_leaving_a_locked_cart_is_warned_and_confirmations_reset(client, users, db):
    sid, hs, ids = _locked_squad(client, users, 3)
    d = _payments(client, sid, hs[0])
    assert _ack(client, sid, hs[0], [(ids[0], _row(d, ids[0])["remaining"]), (ids[2], 100)]).status_code == 200
    check = client.get(f"/api/squads/{sid}/leave-check", headers=hs[2]).json()
    assert check["canLeave"] and check["unlocksCart"] and check["outstanding"] == _row(d, ids[2])["remaining"] - 100
    assert any("still outstanding" in w for w in check["warnings"])
    assert any("covered part of your share" in w for w in check["warnings"])
    assert client.post(f"/api/squads/{sid}/leave", headers=hs[2]).status_code == 428   # must confirm the warning
    assert client.post(f"/api/squads/{sid}/leave", headers=hs[2], json={"confirm": True}).status_code == 200
    s = client.get(f"/api/squads/{sid}", headers=hs[0]).json()
    assert s["status"] == "open" and ids[2] not in [m["id"] for m in s["members"]]
    assert all(i["user"]["id"] != ids[2] for i in client.get(f"/api/squads/{sid}/cart", headers=hs[0]).json()["items"])
    # nothing was silently erased: the confirmations are voided and audited
    txns = db.scalars(select(PaymentTransaction).where(PaymentTransaction.squad_id == sid)).all()
    assert txns and all(t.status == "voided" for t in txns)
    assert any("left the squad" in m for m in _activity(client, sid, hs[1]))


def test_organizer_can_leave_and_hands_over_but_keeps_organizer_only_controls(client, users, db):
    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    for h in hs:
        _add(client, sid, h, plain[0])
    # organizer-only actions stay organizer-only
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[1]).status_code == 403
    from tests.test_pay_first_and_groups import _iso

    assert client.patch(f"/api/squads/{sid}", headers=hs[1], json={"order_deadline": _iso(200)}).status_code == 403
    check = client.get(f"/api/squads/{sid}/leave-check", headers=hs[0]).json()
    assert check["newOrganizer"]
    r = client.post(f"/api/squads/{sid}/leave", headers=hs[0], json={"confirm": True})
    assert r.status_code == 200 and r.json()["newOrganizer"] == check["newOrganizer"]
    s = client.get(f"/api/squads/{sid}", headers=hs[1]).json()
    assert s["organizer"]["id"] == ids[1] and s["myRole"] == "organizer"
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[2]).status_code == 403
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[1]).status_code == 200
    assert client.get(f"/api/squads/{sid}", headers=hs[0]).status_code == 404          # former organizer is out


def test_regular_member_can_delete_with_name_confirmation_and_history_is_kept(client, users, db):
    from tests.test_pay_first_and_groups import _complete_order

    sq, hs, ids, plain = _squad_with(client, users, 3, name="Hostel B pizza night")
    sid = sq["id"]
    for h in hs:
        _add(client, sid, h, plain[0])
    _complete_order(client, sid, hs, ids)                                              # an order was placed and paid
    gid = client.get(f"/api/squads/{sid}", headers=hs[0]).json()["group"]["id"]
    order_id = db.scalar(select(Order.id).where(Order.squad_id == sid))
    check = client.get(f"/api/squad-groups/{gid}/delete-check", headers=hs[2]).json()
    assert check["canDelete"] and check["name"] == "Hostel B pizza night"
    assert any("kept" in w for w in check["warnings"])
    assert client.delete(f"/api/squad-groups/{gid}", headers=hs[2]).status_code == 428  # name not typed
    assert client.delete(f"/api/squad-groups/{gid}", headers=hs[2], params={"confirm_name": "wrong"}).status_code == 428
    assert client.delete(f"/api/squad-groups/{gid}", headers=users["h"][3], params={"confirm_name": "Hostel B pizza night"}).status_code == 403
    assert client.delete(f"/api/squad-groups/{gid}", headers=hs[2], params={"confirm_name": "hostel b  PIZZA night"}).status_code == 200
    assert client.get(f"/api/squads/{sid}", headers=hs[0]).status_code == 404
    assert all(s["id"] != sid for s in client.get("/api/squads", headers=hs[1]).json())
    # soft delete: the order, its bill and every payment record survive and stay visible
    assert any(o["id"] == order_id for o in client.get("/api/orders", headers=hs[1]).json())
    assert client.get(f"/api/orders/{order_id}", headers=hs[1]).status_code == 200
    assert db.scalar(select(func.count()).select_from(PaymentTransaction).where(PaymentTransaction.squad_id == sid)) == 3
    assert db.scalar(select(func.count()).select_from(ActivityEvent).where(
        ActivityEvent.squad_id == sid, ActivityEvent.type == "squad_deleted")) == 1


def test_delete_cancels_an_unplaced_order_but_never_an_order_in_progress(client, users, db):
    sid, hs, ids = _locked_squad(client, users, 3)
    gid = client.get(f"/api/squads/{sid}", headers=hs[0]).json()["group"]["id"]
    d = _payments(client, sid, hs[1])
    _ack(client, sid, hs[1], [(ids[1], _row(d, ids[1])["remaining"])])
    name = client.get(f"/api/squad-groups/{gid}/delete-check", headers=hs[1]).json()["name"]
    # an order being placed right now can't be disrupted
    squad = db.get(Squad, sid)
    squad.status = "ordering"
    db.commit()
    check = client.get(f"/api/squad-groups/{gid}/delete-check", headers=hs[1]).json()
    assert check["canDelete"] is False and "being placed" in check["reason"]
    assert client.delete(f"/api/squad-groups/{gid}", headers=hs[1], params={"confirm_name": name}).status_code == 409
    assert client.post(f"/api/squad-groups/{gid}/archive", headers=hs[1]).status_code == 409
    squad.status = "locked"
    db.commit()
    # locked, partly paid: deleting cancels it for everyone and voids the confirmations
    check = client.get(f"/api/squad-groups/{gid}/delete-check", headers=hs[1]).json()
    assert check["canDelete"] and any("voided" in w for w in check["warnings"])
    assert client.delete(f"/api/squad-groups/{gid}", headers=hs[1], params={"confirm_name": name}).status_code == 200
    db.expire_all()
    assert db.get(Squad, sid).status == "cancelled"
    assert all(t.status == "voided" for t in db.scalars(select(PaymentTransaction).where(PaymentTransaction.squad_id == sid)))
    assert db.scalar(select(func.count()).select_from(SquadMember).where(SquadMember.squad_id == sid)) == 3  # rows kept
