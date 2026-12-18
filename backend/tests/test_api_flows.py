"""HTTP-level tests of CampusBite's own flows (demo catalogue, simulated checkout)."""
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from tests.conftest import login


def _iso(delta_minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=delta_minutes)).isoformat()


@pytest.fixture()
def users(client, demo_users):
    regular = [u for u in demo_users if not u["isAdmin"]]
    return {
        "ids": [u["id"] for u in regular],
        "h": [login(client, u["id"]) for u in regular],
        "admin": login(client, next(u["id"] for u in demo_users if u["isAdmin"])),
    }


def _pizza(client, h):
    rests = client.get("/api/restaurants", params={"source": "demo", "q": "pizza"}, headers=h).json()["restaurants"]
    r = next(x for x in rests if "Pizzeria" in x["name"])
    menu = client.get(f"/api/restaurants/demo/{r['id']}/menu", headers=h).json()
    items = [i for c in menu["categories"] for i in c["items"]]
    plain = next(i for i in items if not i["customizations"].get("variantsV2") and not i["customizations"].get("addons"))
    custom = next(i for i in items if i["customizations"].get("variantsV2"))
    sel = {"variants": [{"groupId": g["groupId"], "variationId": g["variations"][0]["id"]}
                        for g in custom["customizations"]["variantsV2"]], "addons": []}
    return r, plain, custom, sel


def _squad(client, h, rid, **kw):
    body = {"name": "Test squad", "restaurant_source": "demo", "restaurant_id": str(rid),
            "join_deadline": _iso(60), "order_deadline": _iso(120), "is_private": True} | kw
    r = client.post("/api/squads", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ auth

def test_signup_login_me_and_password_reset(client):
    r = client.post("/api/auth/signup", json={"name": "New Student", "email": "new.student@uni.campusbite.app", "password": "password123"})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/me", headers=h).json()["email"] == "new.student@uni.campusbite.app"
    assert client.post("/api/auth/signup", json={"name": "Dup", "email": "new.student@uni.campusbite.app", "password": "password123"}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "new.student@uni.campusbite.app", "password": "wrong-pass"}).status_code == 401
    r = client.patch("/api/me", json={"phone": "9876543210", "food_preferences": ["Vegetarian"]}, headers=h)
    assert r.status_code == 200, r.text

    link = client.post("/api/auth/forgot-password", json={"email": "new.student@uni.campusbite.app"}).json()["devResetLink"]
    token = parse_qs(urlparse(link).query)["token"][0]
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "newpassword1"}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "again12345"}).status_code == 400
    assert client.post("/api/auth/login", json={"email": "new.student@uni.campusbite.app", "password": "newpassword1"}).status_code == 200


def test_protected_routes_need_auth(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/squads").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401


def test_campusbite_login_is_not_a_swiggy_connection(client, users):
    st = client.get("/api/swiggy/status", headers=users["h"][0]).json()
    assert st["connected"] is False and len(st["tools"]) == 20
    r = client.get("/api/restaurants", params={"source": "swiggy", "q": "pizza"}, headers=users["h"][0])
    assert r.status_code == 409 or r.status_code == 401 or r.status_code == 403
    assert r.json()["swiggy"]["kind"] == "not_connected"


def test_admin_only(client, users):
    assert client.get("/api/admin/overview", headers=users["admin"]).status_code == 200
    assert client.get("/api/admin/overview", headers=users["h"][0]).status_code == 403


# ---------------------------------------------------------------- squads

def test_invites_privacy_duplicates_revocation(client, users):
    a, b, c, d = users["h"][:4]
    r, *_ = _pizza(client, a)
    squad = _squad(client, a, r["id"], member_limit=3)
    sid = squad["id"]
    inv = client.get(f"/api/squads/{sid}/invite", headers=a).json()
    assert client.get(f"/api/squads/{sid}", headers=b).status_code == 404     # private
    assert client.get(f"/api/squads/{sid}/invite", headers=b).status_code in (403, 404)
    preview = client.get(f"/api/invites/{inv['token']}").json()
    assert preview["squadId"] is None and preview["problem"] is None
    assert client.post(f"/api/invites/{inv['token']}/join", headers=b).status_code == 200
    again = client.post(f"/api/invites/{inv['token']}/join", headers=b)
    assert again.status_code in (200, 409)
    squad = client.get(f"/api/squads/{sid}", headers=a).json()
    assert len([m for m in squad["members"] if m["id"] == users["ids"][1]]) == 1

    client.post(f"/api/squads/{sid}/invite/revoke", headers=a)
    assert client.get(f"/api/squads/{sid}/invite", headers=a).json() is None  # reading never re-creates
    assert client.post(f"/api/invites/{inv['token']}/join", headers=c).status_code in (403, 404, 409, 410)
    new = client.post(f"/api/squads/{sid}/invite/regenerate", headers=a).json()
    assert new["token"] != inv["token"]
    assert client.post(f"/api/invites/code/{new['joinCode']}/join", headers=c).status_code == 200
    # member limit 3 reached
    assert client.post(f"/api/invites/code/{new['joinCode']}/join", headers=d).status_code in (403, 409, 410)


def test_expired_invite_rejected(client, users):
    a, b = users["h"][:2]
    r, *_ = _pizza(client, a)
    sid = _squad(client, a, r["id"])["id"]
    inv = client.get(f"/api/squads/{sid}/invite", headers=a).json()
    from app.db.session import SessionLocal
    from app.models import Invitation, Squad
    s = SessionLocal()
    sq = s.get(Squad, sid)
    sq.join_deadline = datetime.utcnow() - timedelta(minutes=1)
    for i in s.query(Invitation).filter_by(squad_id=sid):
        i.expires_at = datetime.utcnow() - timedelta(minutes=1)
    s.commit()
    s.close()
    assert client.get(f"/api/invites/{inv['token']}").json()["problem"]
    assert client.post(f"/api/invites/{inv['token']}/join", headers=b).status_code in (403, 409, 410)


def test_deadlines_validated(client, users):
    a = users["h"][0]
    r, *_ = _pizza(client, a)
    bad = client.post("/api/squads", headers=a, json={
        "name": "Bad", "restaurant_source": "demo", "restaurant_id": str(r["id"]),
        "join_deadline": _iso(120), "order_deadline": _iso(60)})
    assert bad.status_code == 422
    past = client.post("/api/squads", headers=a, json={
        "name": "Past", "restaurant_source": "demo", "restaurant_id": str(r["id"]),
        "join_deadline": _iso(-10), "order_deadline": _iso(60)})
    assert past.status_code == 422


def test_full_demo_squad_flow(client, users):
    a, b, c = users["h"][:3]
    ia, ib, ic = users["ids"][:3]
    r, plain, custom, sel = _pizza(client, a)
    sid = _squad(client, a, r["id"])["id"]
    code = client.get(f"/api/squads/{sid}/invite", headers=a).json()["joinCode"]
    for h in (b, c):
        assert client.post(f"/api/invites/code/{code}/join", headers=h).status_code == 200

    assert client.post(f"/api/squads/{sid}/cart", headers=a, json={"item_id": str(plain["id"]), "quantity": 2}).status_code == 200
    assert client.post(f"/api/squads/{sid}/cart", headers=b, json={"item_id": str(custom["id"])}).status_code == 422  # selection needed
    assert client.post(f"/api/squads/{sid}/cart", headers=b, json={"item_id": str(custom["id"]), "selection": sel}).status_code == 200
    cart = client.get(f"/api/squads/{sid}/cart", headers=c).json()
    aid = next(x["id"] for x in cart["items"] if x["user"]["id"] == ia)
    assert client.patch(f"/api/squads/{sid}/cart/{aid}", headers=b, json={"quantity": 9}).status_code == 403
    assert client.delete(f"/api/squads/{sid}/cart/{aid}", headers=b).status_code == 403
    assert client.patch(f"/api/squads/{sid}/cart/{aid}", headers=a, json={"quantity": 1}).status_code == 200

    # shared item room: disagreement is never silently overwritten
    room = client.post(f"/api/squads/{sid}/shared", headers=b, json={
        "item_id": str(custom["id"]), "invitee_ids": [ia, ic], "split_method": "percentage"}).json()
    rid = room["id"]
    client.post(f"/api/squads/{sid}/shared/{rid}/respond", headers=a, json={"accept": True})
    client.post(f"/api/squads/{sid}/shared/{rid}/respond", headers=c, json={"accept": True})
    client.post(f"/api/squads/{sid}/shared/{rid}/preference", headers=c, json={"selection": sel, "note": "thin crust pls"})
    bad = client.post(f"/api/squads/{sid}/shared/{rid}/proposal", headers=b,
                      json={"selection": sel, "split_method": "percentage", "weights": {ia: 50, ib: 30, ic: 10}})
    assert bad.status_code == 422
    room = client.post(f"/api/squads/{sid}/shared/{rid}/proposal", headers=b,
                       json={"selection": sel, "split_method": "percentage", "weights": {ia: 50, ib: 30, ic: 20}}).json()
    v1 = room["proposal"]["version"]
    client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=a, json={"version": v1})
    # a counter-proposal resets confirmations
    room = client.post(f"/api/squads/{sid}/shared/{rid}/proposal", headers=c,
                       json={"selection": sel, "split_method": "percentage", "weights": {ia: 40, ib: 30, ic: 30}}).json()
    v2 = room["proposal"]["version"]
    assert v2 == v1 + 1
    assert not next(p for p in room["participants"] if p["userId"] == ia)["confirmed"]
    assert client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=a, json={"version": v1}).status_code == 409
    assert client.post(f"/api/squads/{sid}/shared/{rid}/add-to-cart", headers=b).status_code == 409  # not agreed yet
    for h in (a, b):
        client.post(f"/api/squads/{sid}/shared/{rid}/confirm", headers=h, json={"version": v2})
    room = client.get(f"/api/squads/{sid}/shared/{rid}", headers=a).json()
    assert room["status"] == "agreed"
    assert sum(p["shareAmount"] for p in room["participants"]) == room["proposal"]["total"]
    assert client.post(f"/api/squads/{sid}/shared/{rid}/add-to-cart", headers=b).status_code == 200

    # lock + immutable snapshot
    assert client.post(f"/api/squads/{sid}/lock", headers=b).status_code == 403
    assert client.post(f"/api/squads/{sid}/lock", headers=a).status_code == 200
    assert client.post(f"/api/squads/{sid}/cart", headers=c, json={"item_id": str(plain["id"])}).status_code == 409

    bill = client.get(f"/api/squads/{sid}/bill", headers=c).json()
    est = bill["estimate"]
    assert sum(m["total"] for m in est["members"]) == est["total"]
    assert est["kind"] == "estimate"

    # pay before ordering: the bill is approved at lock and every member pays first
    s = client.get(f"/api/squads/{sid}", headers=a).json()
    assert s["payments"]["open"] and s["payments"]["paidCount"] == 0 and s["payments"]["memberCount"] == 3
    assert client.post(f"/api/squads/{sid}/checkout/demo/place", headers=a, json={"choice_key": "demo_cod", "confirm": True}).status_code == 409
    pay = client.get(f"/api/squads/{sid}/payments", headers=b).json()
    due = {m["userId"]: m["amountDue"] for m in pay["members"]}
    assert sum(due.values()) == pay["total"] == pay["bill"]["total"]

    def ack(h, covers):
        return client.post(f"/api/squads/{sid}/payments/acknowledge", headers=h,
                           json={"bill_id": pay["billId"], "covers": [{"user_id": u, "amount": x} for u, x in covers]})

    assert ack(b, [(ib, due[ib])]).status_code == 200                                   # own share
    assert ack(c, [(ib, due[ib])]).status_code == 409                                   # already covered
    assert client.post(f"/api/squads/{sid}/checkout/demo/place", headers=a, json={"choice_key": "demo_cod", "confirm": True}).status_code == 409
    ia = next(u for u in due if u not in (ib, ic))
    assert ack(a, [(ia, due[ia]), (ic, due[ic])]).status_code == 200                    # own + on behalf of c
    assert client.post(f"/api/squads/{sid}/checkout/demo/place", headers=b, json={"choice_key": "demo_cod", "confirm": True}).status_code == 403
    assert client.post(f"/api/squads/{sid}/checkout/demo/place", headers=a, json={"choice_key": "demo_cod", "confirm": False}).status_code == 428
    order = client.post(f"/api/squads/{sid}/checkout/demo/place", headers=a, json={"choice_key": "demo_cod", "confirm": True}).json()
    assert order["isSimulated"] is True
    assert client.post(f"/api/squads/{sid}/checkout/demo/place", headers=a, json={"choice_key": "demo_cod", "confirm": True}).status_code == 409

    # receipts stay visible after the order; there is no post-order settlement to chase
    paid = client.get(f"/api/squads/{sid}/payments", headers=b).json()
    assert {m["userId"]: m["status"] for m in paid["members"]} == {ia: "paid", ib: "paid", ic: "on_behalf"}
    assert client.get(f"/api/squads/{sid}/settlements", headers=b).json()["items"] == []
    acts = client.get(f"/api/squads/{sid}/activity", headers=c).json()
    assert len(acts) > 5


def test_leave_removes_own_items(client, users):
    a, b = users["h"][:2]
    r, plain, *_ = _pizza(client, a)
    sid = _squad(client, a, r["id"])["id"]
    code = client.get(f"/api/squads/{sid}/invite", headers=a).json()["joinCode"]
    client.post(f"/api/invites/code/{code}/join", headers=b)
    client.post(f"/api/squads/{sid}/cart", headers=b, json={"item_id": str(plain["id"])})
    assert client.post(f"/api/squads/{sid}/leave", headers=b).status_code == 428                 # warned first
    assert client.post(f"/api/squads/{sid}/leave", headers=b, json={"confirm": True}).status_code == 200
    cart = client.get(f"/api/squads/{sid}/cart", headers=a).json()
    assert cart["items"] == []
    check = client.get(f"/api/squads/{sid}/leave-check", headers=a).json()
    assert check["cancelsSquad"] is True                                                         # last member
    assert client.post(f"/api/squads/{sid}/leave", headers=a, json={"confirm": True}).status_code == 200


def test_personal_demo_order_and_reorder(client, users):
    h = users["h"][3]
    r, plain, *_ = _pizza(client, h)
    client.delete("/api/cart", headers=h)
    assert client.post("/api/cart/items", headers=h, json={"source": "demo", "restaurant_id": r["id"], "item_id": plain["id"], "quantity": 2}).status_code == 200
    order = client.post("/api/cart/demo/place", headers=h, json={"choice_key": "demo_upi", "confirm": True}).json()
    assert order["isSimulated"] and order["status"] == "placed"
    assert client.get(f"/api/orders/{order['id']}", headers=users["h"][0]).status_code == 404
    assert client.post(f"/api/orders/{order['id']}/reorder", headers=h).status_code == 200
    assert client.get("/api/cart", headers=h).json()["items"]
