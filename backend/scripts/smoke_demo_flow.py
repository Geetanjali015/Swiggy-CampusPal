"""End-to-end smoke test of the DEMO squad flow against a running backend.

Usage (PowerShell, from backend/):
    .venv\\Scripts\\python.exe scripts\\smoke_demo_flow.py [http://localhost:8000]

Uses only demo data and the simulated checkout. It never talks to Swiggy.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
c = httpx.Client(base_url=BASE, timeout=20)


def call(method: str, path: str, token: str | None = None, expect: int | tuple = 200, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = c.request(method, path, headers=headers, **kw)
    ok = r.status_code in (expect if isinstance(expect, tuple) else (expect,))
    if not ok:
        raise SystemExit(f"FAIL {method} {path} -> {r.status_code}: {r.text[:500]}")
    print(f"ok  {method:6} {path} -> {r.status_code}")
    return r.json() if r.content else None


def login(uid: int) -> str:
    return call("POST", "/api/auth/demo-login", json={"user_id": uid})["token"]


def main() -> None:
    call("GET", "/api/health")
    users = call("GET", "/api/auth/demo-users")
    aditi, priya, rahul = (login(u["id"]) for u in users[:3])
    ids = [u["id"] for u in users[:3]]

    home = call("GET", "/api/home", aditi)
    rests = call("GET", "/api/restaurants", aditi, params={"source": "demo", "veg": "false"})
    items = rests["restaurants"]
    pizza = next(r for r in items if "Pizzeria" in r["name"])
    menu = call("GET", f"/api/restaurants/demo/{pizza['id']}/menu", aditi)
    all_items = [i for cat in menu["categories"] for i in cat["items"]]
    plain = next(i for i in all_items if not (i.get("customizations") or {}).get("variantsV2"))
    custom = next(i for i in all_items if (i.get("customizations") or {}).get("variantsV2"))
    sel = {"variants": [{"groupId": g["groupId"], "variationId": g["variations"][0]["id"]}
                        for g in custom["customizations"]["variantsV2"]], "addons": []}

    now = datetime.now(timezone.utc)
    squad = call("POST", "/api/squads", aditi, json={
        "name": "Hostel B pizza night", "restaurant_source": "demo", "restaurant_id": str(pizza["id"]),
        "join_deadline": (now + timedelta(hours=1)).isoformat(),
        "order_deadline": (now + timedelta(hours=2)).isoformat(), "is_private": True,
    })
    sid = squad["id"]
    inv = call("GET", f"/api/squads/{sid}/invite", aditi)
    token, code = inv["token"], inv["joinCode"]

    call("GET", f"/api/squads/{sid}", priya, expect=404)           # private: not visible before joining
    call("GET", f"/api/invites/{token}", priya)
    call("POST", f"/api/invites/{token}/join", priya)
    call("POST", f"/api/invites/{token}/join", priya, expect=(200, 409))  # duplicate join is harmless
    call("POST", f"/api/invites/code/{code}/join", rahul)

    a_item = call("POST", f"/api/squads/{sid}/cart", aditi, json={"item_id": str(plain["id"]), "quantity": 2})
    call("POST", f"/api/squads/{sid}/cart", priya, json={"item_id": str(custom["id"]), "quantity": 1, "selection": sel})
    cart = call("GET", f"/api/squads/{sid}/cart", rahul)
    aid = a_item["id"] if "id" in a_item else cart["items"][0]["id"]
    call("PATCH", f"/api/squads/{sid}/cart/{aid}", priya, json={"quantity": 5}, expect=403)  # cannot edit others' items

    room = call("POST", f"/api/squads/{sid}/shared", priya, json={
        "item_id": str(custom["id"]), "quantity": 1, "invitee_ids": [ids[0], ids[2]], "split_method": "equal"})
    rid = room["id"]
    call("POST", f"/api/squads/{sid}/shared/{rid}/respond", aditi, json={"accept": True})
    call("POST", f"/api/squads/{sid}/shared/{rid}/respond", rahul, json={"accept": True})
    room = call("POST", f"/api/squads/{sid}/shared/{rid}/proposal", priya, json={"selection": sel, "split_method": "equal"})
    v = room["proposal"]["version"]
    call("POST", f"/api/squads/{sid}/shared/{rid}/confirm", aditi, json={"version": v})
    call("POST", f"/api/squads/{sid}/shared/{rid}/confirm", rahul, json={"version": v - 1}, expect=409)  # stale version
    room = call("POST", f"/api/squads/{sid}/shared/{rid}/confirm", rahul, json={"version": v})
    assert room["status"] == "agreed", room["status"]
    call("POST", f"/api/squads/{sid}/shared/{rid}/add-to-cart", priya)

    call("POST", f"/api/squads/{sid}/messages", rahul, json={"body": "Extra napkins please"})
    call("POST", f"/api/squads/{sid}/lock", priya, expect=403)
    call("POST", f"/api/squads/{sid}/lock", aditi)
    call("POST", f"/api/squads/{sid}/cart", rahul, json={"item_id": str(plain["id"])}, expect=409)  # locked

    bill = call("GET", f"/api/squads/{sid}/bill", aditi)
    est = bill["estimate"] if "estimate" in bill else bill
    shares = est["members"]
    total = est["total"]
    assert sum(m["total"] for m in shares) == total, "allocations must reconcile exactly"
    print(f"    estimate total {total} paise, shares {[m['total'] for m in shares]}")

    call("POST", f"/api/squads/{sid}/bill/approve-estimate", aditi, expect=(200, 409))  # approved at lock
    opts = call("GET", f"/api/squads/{sid}/checkout/demo/options", aditi)
    key = opts["options"][0]["key"]
    # pay before ordering: blocked until every share is covered (demo acknowledgements; no money moves)
    call("POST", f"/api/squads/{sid}/checkout/demo/place", aditi, json={"choice_key": key, "confirm": True}, expect=409)
    pay = call("GET", f"/api/squads/{sid}/payments", rahul)
    assert sum(m["amountDue"] for m in pay["members"]) == pay["total"], "shares must add up to the total"
    due = {m["userId"]: m["remaining"] for m in pay["members"]}

    def ack(who, covers):
        return call("POST", f"/api/squads/{sid}/payments/acknowledge", who,
                    json={"bill_id": pay["billId"], "covers": [{"user_id": u, "amount": due[u]} for u in covers]})

    ack(aditi, [ids[0]])
    ack(priya, [ids[1], ids[2]])  # Priya covers her own share and Rahul's
    pay = call("GET", f"/api/squads/{sid}/payments", rahul)
    assert pay["summary"]["ready"], pay["summary"]
    call("POST", f"/api/squads/{sid}/checkout/demo/place", aditi, json={"choice_key": key, "confirm": False}, expect=(400, 422, 428))
    order = call("POST", f"/api/squads/{sid}/checkout/demo/place", aditi, json={"choice_key": key, "confirm": True})
    assert order.get("isSimulated") or order.get("order", {}).get("isSimulated"), "sample-restaurant order must be marked as practice"
    call("GET", f"/api/squads/{sid}/activity", rahul)
    call("GET", "/api/orders", aditi)
    notes = call("GET", "/api/notifications", priya)
    call("POST", "/api/notifications/read-all", priya)
    print("\nDEMO squad flow passed.")

    # Personal order flow
    dosa = next((r for r in items if "Dosa" in r["name"]), None) or next(r for r in items if r is not pizza)  # whichever is open now
    dmenu = call("GET", f"/api/restaurants/demo/{dosa['id']}/menu", rahul)
    ditem = next(i for cat in dmenu["categories"] for i in cat["items"]
                 if not (i.get("customizations") or {}).get("variantsV2") and not (i.get("customizations") or {}).get("addons"))
    call("POST", "/api/cart/items", rahul, json={"source": "demo", "restaurant_id": dosa["id"], "item_id": ditem["id"],
                                               "quantity": 2, "replace_cart": True})
    call("POST", "/api/cart/items", rahul, json={"source": "demo", "restaurant_id": pizza["id"], "item_id": str(plain["id"])},
         expect=409)  # different restaurant needs explicit replace
    pc = call("GET", "/api/cart", rahul)
    popts = call("GET", "/api/cart/demo/payment-options", rahul)
    porder = call("POST", "/api/cart/demo/place", rahul, json={"choice_key": popts["options"][0]["key"], "confirm": True})
    oid = porder["id"]
    call("GET", f"/api/orders/{oid}", rahul)
    call("GET", f"/api/orders/{oid}", priya, expect=(403, 404))
    call("POST", f"/api/orders/{oid}/reorder", rahul)
    call("GET", "/api/cart", rahul)
    call("GET", "/api/dishes/search", rahul, params={"q": "biryani"})
    adm = login(next(u["id"] for u in users if u["isAdmin"]))
    call("GET", "/api/admin/overview", adm)
    call("GET", "/api/admin/overview", rahul, expect=403)
    call("GET", "/api/swiggy/status", rahul)
    print("\nPersonal + admin flow passed.")


if __name__ == "__main__":
    main()
