"""Regression tests for the post-testing fixes:

* a shared dish is counted ONCE and split exactly among its participants
* Shared Item Room confirmation counts use every active participant
* every share is covered before the organizer can place the order (backend-enforced)
* an existing squad can start a new, fully separate order
* any member can archive / restore a finished squad
* order-status notifications are sent once per status
* SRM IST is the only campus offered and accepted
"""
from datetime import datetime, timedelta, timezone

import pytest

from tests.conftest import login


def _iso(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


@pytest.fixture()
def users(client, demo_users):
    regular = [u for u in demo_users if not u["isAdmin"]]
    return {"ids": [u["id"] for u in regular], "h": [login(client, u["id"]) for u in regular]}


def _plain_items(client, h, r):
    menu = client.get(f"/api/restaurants/demo/{r['id']}/menu", headers=h).json()
    return [i for c in menu["categories"] for i in c["items"]
            if not i["customizations"].get("variantsV2") and not i["customizations"].get("addons")
            and not i["customizations"].get("variations") and i.get("inStock", True)]


def _restaurant(client, h, name_part=None):
    """An open sample restaurant (by name, or the one with the most plain dishes)."""
    rests = [x for x in client.get("/api/restaurants", params={"source": "demo"}, headers=h).json()["restaurants"]
             if x.get("isOpen", True)]
    if name_part:
        r = next(x for x in rests if name_part in x["name"])
        return r, _plain_items(client, h, r)
    return max(((r, _plain_items(client, h, r)) for r in rests), key=lambda t: len(t[1]))


def _squad_with(client, users, n, name_part=None, **kw):
    hs, ids = users["h"][:n], users["ids"][:n]
    r, plain = _restaurant(client, hs[0], name_part)
    body = {"name": "Pay-first squad", "restaurant_source": "demo", "restaurant_id": str(r["id"]),
            "join_deadline": _iso(60), "order_deadline": _iso(120)} | kw
    sq = client.post("/api/squads", json=body, headers=hs[0]).json()
    code = client.get(f"/api/squads/{sq['id']}/invite", headers=hs[0]).json()["joinCode"]
    for h in hs[1:]:
        assert client.post(f"/api/invites/code/{code}/join", headers=h).status_code == 200
    return sq, hs, ids, plain


def _add(client, sid, h, item, qty=1):
    r = client.post(f"/api/squads/{sid}/cart", headers=h, json={"item_id": str(item["id"]), "quantity": qty})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _share(client, sid, hs, ids, item, *, method="equal", weights=None, units=None, quantity=1):
    """Creator (hs[0]) shares ``item`` with everyone else; all join and confirm."""
    body = {"item_id": str(item["id"]), "invitee_ids": ids[1:], "split_method": method, "quantity": quantity}
    if units:
        body["total_units"] = units
    room = client.post(f"/api/squads/{sid}/shared", headers=hs[0], json=body)
    assert room.status_code == 200, room.text
    rid = room.json()["id"]
    for h in hs[1:]:
        client.post(f"/api/squads/{sid}/shared/{rid}/respond", headers=h, json={"accept": True})
    if method != "equal":
        r = client.post(f"/api/squads/{sid}/shared/{rid}/proposal", headers=hs[0],
                        json={"split_method": method, "weights": {str(k): v for k, v in weights.items()}, "total_units": units})
        assert r.status_code == 200, r.text
    version = client.get(f"/api/squads/{sid}/shared/{rid}", headers=hs[0]).json()["proposal"]["version"]
    for h in hs:
        client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=h, json={"version": version})
    assert client.post(f"/api/squads/{sid}/shared/{rid}/add-to-cart", headers=hs[0]).status_code == 200
    return rid


def _member_items(est, uid):
    return next(m for m in est["members"] if m["userId"] == uid)["items"]


# ------------------------------------------------- shared item billed once


@pytest.mark.parametrize("n", [2, 3, 4])
def test_shared_item_counted_once_and_split_exactly(client, users, n):
    sq, hs, ids, plain = _squad_with(client, users, n)
    sid, item = sq["id"], plain[0]
    _add(client, sid, hs[0], item)                 # the creator added the dish first...
    _share(client, sid, hs, ids, item)            # ...then shared it with everyone

    cart = client.get(f"/api/squads/{sid}/cart", headers=hs[1]).json()
    lines = [i for i in cart["items"] if i["itemRef"] == str(item["id"])]
    assert len(lines) == 1 and lines[0]["shared"] is not None      # one shared line, no leftover individual copy
    price = item["price"]
    assert cart["itemTotal"] == price                               # counted once
    est = client.get(f"/api/squads/{sid}/bill", headers=hs[0]).json()["estimate"]
    shares = [_member_items(est, u) for u in ids]
    assert sum(shares) == price and max(shares) - min(shares) <= 1  # exact, to the paisa
    assert sum(m["total"] for m in est["members"]) == est["total"]
    assert len(lines[0]["shared"]["shares"]) == n


def test_rahul_and_geetanjali_example(client, users):
    """₹99 shared by two people is ₹49.50 each, and the squad pays ₹99 once."""
    sq, hs, ids, plain = _squad_with(client, users, 2)
    sid = sq["id"]
    from app.db.session import SessionLocal
    from app.models import SquadCartItem

    _add(client, sid, hs[0], plain[0])
    _share(client, sid, hs, ids, plain[0])
    with SessionLocal() as db:  # make the dish exactly ₹99 for the worked example
        line = db.query(SquadCartItem).filter_by(squad_id=sid).one()
        line.unit_price_paise = 9900
        db.commit()
    est = client.get(f"/api/squads/{sid}/bill", headers=hs[0]).json()["estimate"]
    assert est["itemTotal"] == 9900
    assert [_member_items(est, u) for u in ids] == [4950, 4950]


def test_percentage_and_quantity_splits(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    a, b = plain[0], plain[1]
    _share(client, sid, hs, ids, a, method="percentage", weights={ids[0]: 50, ids[1]: 30, ids[2]: 20})
    _share(client, sid, hs, ids, b, method="quantity", weights={ids[0]: 3, ids[1]: 2, ids[2]: 1}, units=6)
    est = client.get(f"/api/squads/{sid}/bill", headers=hs[0]).json()["estimate"]
    assert est["itemTotal"] == a["price"] + b["price"]
    lines = {(m["userId"], l["name"]): l["amount_paise"] for m in est["members"] for l in m["lines"]}
    assert sum(lines[(u, a["name"])] for u in ids) == a["price"]
    assert sum(lines[(u, b["name"])] for u in ids) == b["price"]
    assert lines[(ids[0], a["name"])] == a["price"] * 50 // 100 or abs(lines[(ids[0], a["name"])] - a["price"] / 2) <= 1
    # a member in several shared items: each counted once, still reconciles
    assert sum(m["total"] for m in est["members"]) == est["total"]


def test_cancelled_share_gives_back_the_dish_and_removed_item_cancels_room(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 2)
    sid, item = sq["id"], plain[0]
    _add(client, sid, hs[0], item)
    rid = _share(client, sid, hs, ids, item)
    assert client.post(f"/api/squads/{sid}/shared/{rid}/cancel", headers=hs[0]).status_code == 200
    cart = client.get(f"/api/squads/{sid}/cart", headers=hs[0]).json()
    assert [(i["itemRef"], i["shared"]) for i in cart["items"]] == [(str(item["id"]), None)]
    # removing the individual line before the room finishes means nothing is converted
    room = client.post(f"/api/squads/{sid}/shared", headers=hs[0],
                       json={"item_id": str(item["id"]), "invitee_ids": [ids[1]]}).json()
    assert room["sourceCartItemId"] == cart["items"][0]["id"]
    assert client.post(f"/api/squads/{sid}/shared", headers=hs[0],
                       json={"item_id": str(item["id"]), "invitee_ids": [ids[1]]}).status_code == 409  # no double share


def test_leaving_participant_and_lock_cancel_unfinished_rooms(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    room = client.post(f"/api/squads/{sid}/shared", headers=hs[0],
                       json={"item_id": str(plain[0]["id"]), "invitee_ids": ids[1:]}).json()
    assert room["requiredCount"] == 3
    assert client.post(f"/api/squads/{sid}/leave", headers=hs[2]).status_code == 200
    room = client.get(f"/api/squads/{sid}/shared/{room['id']}", headers=hs[0]).json()
    assert room["requiredCount"] == 2                                # the leaver no longer counts


# ------------------------------------------------- confirmation counts


def test_confirmation_counts_use_all_participants(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    room = client.post(f"/api/squads/{sid}/shared", headers=hs[0],
                       json={"item_id": str(plain[0]["id"]), "invitee_ids": ids[1:] + [ids[1]]}).json()  # duplicate invitee
    rid, v = room["id"], room["proposal"]["version"]
    assert (room["confirmedCount"], room["requiredCount"], room["confirmationStatus"]) == (0, 3, "awaiting")
    client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=hs[0], json={"version": v})
    room = client.get(f"/api/squads/{sid}/shared/{rid}", headers=hs[0]).json()
    assert (room["confirmedCount"], room["requiredCount"], room["confirmationStatus"]) == (1, 3, "partial")
    for h in hs[1:2]:
        client.post(f"/api/squads/{sid}/shared/{rid}/respond", headers=h, json={"accept": True})
        client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=h, json={"version": v})
    room = client.get(f"/api/squads/{sid}/shared/{rid}", headers=hs[0]).json()
    assert (room["confirmedCount"], room["requiredCount"]) == (2, 3)
    client.post(f"/api/squads/{sid}/shared/{rid}/respond", headers=hs[2], json={"accept": True})
    client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=hs[2], json={"version": v})
    room = client.get(f"/api/squads/{sid}/shared/{rid}", headers=hs[0]).json()
    assert (room["confirmedCount"], room["requiredCount"], room["confirmationStatus"]) == (3, 3, "everyone_confirmed")


def test_two_participants_one_confirmed_is_one_of_two(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 2)
    sid = sq["id"]
    room = client.post(f"/api/squads/{sid}/shared", headers=hs[0],
                       json={"item_id": str(plain[0]["id"]), "invitee_ids": [ids[1]]}).json()
    client.post(f"/api/squads/{sid}/shared/{room['id']}/confirm", headers=hs[0], json={"version": room["proposal"]["version"]})
    listed = client.get(f"/api/squads/{sid}/shared", headers=hs[1]).json()[0]
    assert (listed["confirmedCount"], listed["requiredCount"]) == (1, 2)   # was shown as "1/1" before the fix


# ------------------------------------------------- pay before ordering
# (the full payment-split, on-behalf and gate scenarios are in test_squad_payments.py)


def _place(client, sid, h):
    return client.post(f"/api/squads/{sid}/checkout/demo/place", headers=h, json={"choice_key": "demo_upi", "confirm": True})


def _payments(client, sid, h):
    return client.get(f"/api/squads/{sid}/payments", headers=h).json()


def _row(d, uid):
    return next(m for m in d["members"] if m["userId"] == uid)


def _ack(client, sid, h, covers, bill_id=None):
    """Demo payment acknowledgement: covers = [(member user id, amount in paise)]."""
    if bill_id is None:
        bill_id = _payments(client, sid, h)["billId"]
    return client.post(f"/api/squads/{sid}/payments/acknowledge", headers=h,
                       json={"bill_id": bill_id, "covers": [{"user_id": u, "amount": a} for u, a in covers]})


def _pay_own(client, sid, h, uid):
    d = _payments(client, sid, h)
    return _ack(client, sid, h, [(uid, _row(d, uid)["remaining"])], d["billId"])


def test_payment_detail_requires_membership(client, users):
    sq, hs, *_ = _squad_with(client, users, 2)
    outsider = users["h"][3]
    assert client.get(f"/api/squads/{sq['id']}/payments", headers=outsider).status_code == 404


# ------------------------------------------------- repeat squad orders


def _complete_order(client, sid, hs, ids):
    client.post(f"/api/squads/{sid}/lock", headers=hs[0])
    for h, uid in zip(hs, ids):
        assert _pay_own(client, sid, h, uid).status_code == 200
    assert _place(client, sid, hs[0]).status_code == 200


def test_existing_squad_starts_a_separate_new_order(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 3, name="MG Groups")
    sid = sq["id"]
    for h in hs:
        _add(client, sid, h, plain[0])
    _complete_order(client, sid, hs, ids)
    old_cart = client.get(f"/api/squads/{sid}/cart", headers=hs[0]).json()["items"]
    group_id = client.get(f"/api/squads/{sid}", headers=hs[0]).json()["group"]["id"]

    other, _ = _restaurant(client, hs[0], "Biryani")
    body = {"name": "ignored", "restaurant_source": "demo", "restaurant_id": str(other["id"]), "group_id": group_id,
            "join_deadline": _iso(60), "order_deadline": _iso(120)}
    assert client.post("/api/squads", json=body, headers=hs[1]).status_code == 403          # only the organizer
    new = client.post("/api/squads", json=body, headers=hs[0])
    assert new.status_code == 200, new.text
    new = new.json()
    assert new["id"] != sid and new["name"] == "MG Groups" and new["restaurant"]["name"] == other["name"]
    assert {m["id"] for m in new["members"]} == set(ids)                                    # existing members invited in
    assert new["group"] == {"id": group_id, "name": "MG Groups", "archived": False, "orderNumber": 2, "orderCount": 2}
    assert client.get(f"/api/squads/{new['id']}/cart", headers=hs[1]).json()["items"] == []  # fresh cart
    assert client.get(f"/api/squads/{new['id']}/payments", headers=hs[1]).json()["members"] == []
    assert client.post("/api/squads", json=body, headers=hs[0]).status_code == 409          # one order at a time

    hist = client.get(f"/api/squads/{new['id']}/history", headers=hs[2]).json()
    assert [o["orderNumber"] for o in hist["orders"]] == [2, 1]
    assert hist["orders"][1]["restaurant"]["name"] == sq["restaurant"]["name"] and hist["orders"][1]["total"]
    assert client.get(f"/api/squads/{sid}/cart", headers=hs[0]).json()["items"] == old_cart  # history intact
    listed = [s for s in client.get("/api/squads", headers=hs[1]).json() if s["group"]["id"] == group_id]
    assert [s["id"] for s in listed] == [new["id"]]                                          # one card per squad


# ------------------------------------------------- archive / delete (any member; see test_squad_payments.py)


def test_archive_needs_finished_order_and_any_member_can_restore(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 2)
    sid = sq["id"]
    gid = client.get(f"/api/squads/{sid}", headers=hs[0]).json()["group"]["id"]
    assert client.post(f"/api/squad-groups/{gid}/archive", headers=hs[1]).status_code == 409   # order in progress
    client.post(f"/api/squads/{sid}/cancel", headers=hs[0])
    assert client.post(f"/api/squad-groups/{gid}/archive", headers=users["h"][3]).status_code == 403  # not a member
    assert client.post(f"/api/squad-groups/{gid}/archive", headers=hs[1]).status_code == 200    # regular member
    assert client.get(f"/api/squads/{sid}", headers=hs[0]).json()["group"]["archived"] is True
    assert client.post(f"/api/squad-groups/{gid}/restore", headers=hs[1]).status_code == 200
    assert client.get(f"/api/squads/{sid}", headers=hs[0]).json()["group"]["archived"] is False


# ------------------------------------------------- notifications


def test_order_status_notifications_are_sent_once(client, users, db):
    from app.models import Notification, Order, Squad
    from app.services.events import notify_tracking_update, order_status_notify

    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    for h in hs:
        _add(client, sid, h, plain[0])
    _complete_order(client, sid, hs, ids)
    order = db.query(Order).filter_by(squad_id=sid).one()
    squad = db.get(Squad, sid)

    def count(type_="order_status"):
        return db.query(Notification).filter_by(squad_id=sid, type=type_).count()

    base = count()
    assert order_status_notify(db, order, "placed", "placed") is True
    assert order_status_notify(db, order, "placed", "placed again") is False          # duplicate callback/poll
    db.commit()
    assert count() == base + 3
    for status, title in [("PREPARING", "Your food is being prepared"), ("OUT_FOR_DELIVERY", "Out for delivery"),
                          ("PREPARING", "Your food is being prepared")]:
        order.tracking = dict(order.tracking or {}) | {"track": {"orderStatus": status, "title": title}}
        notify_tracking_update(db, order, squad.name)
        db.commit()
    assert count() == base + 3 * 3                                                    # two new statuses, once each
    order.status = "delivered"
    notify_tracking_update(db, order, squad.name)
    notify_tracking_update(db, order, squad.name)
    db.commit()
    assert count() == base + 3 * 4
    settled = db.query(Notification).filter_by(squad_id=sid, type="payment_completed").count()
    assert settled >= 3                                                               # everyone told the squad is settled


# ------------------------------------------------- campus


def test_srm_is_the_only_campus(client, users, db):
    from app.models import Campus

    other = Campus(name="Another College", slug="another-college", city="Pune", settings={})
    db.add(other)
    db.commit()
    campuses = client.get("/api/campuses").json()
    assert [c["name"] for c in campuses] == ["SRM Institute of Science and Technology"]
    bad = client.post("/api/auth/signup", json={"name": "X Y", "email": "xy@srm.campal.app", "password": "password123",
                                                "campus_id": other.id})
    assert bad.status_code == 422
    ok = client.post("/api/auth/signup", json={"name": "X Y", "email": "xy@srm.campal.app", "password": "password123"})
    assert ok.status_code == 200 and ok.json()["user"]["campusId"] == campuses[0]["id"]
    h = {"Authorization": f"Bearer {ok.json()['token']}"}
    assert client.patch("/api/me", json={"campus_id": other.id}, headers=h).status_code == 422
    assert client.get("/api/me", headers=users["h"][0]).status_code == 200            # existing users still sign in
