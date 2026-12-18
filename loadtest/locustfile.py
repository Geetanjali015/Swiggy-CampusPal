"""Staged load test for CamPal (sample restaurants only: no Swiggy calls, no
payments, no orders are ever placed).

Each simulated student belongs to a squad of 4: the first member creates it,
the others join with its code. Then they browse (reads) and work on the shared
cart and chat (writes) with 1-4 s of think time, like real users.

    locust -f loadtest/locustfile.py --host http://127.0.0.1:8000 --headless --csv loadtest/results/run

Request names start with R (read), W (write) or S (one-time setup) so the
summary can check the targets: read p95 < 500 ms, write p95 < 800 ms.
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from locust import HttpUser, LoadTestShape, between, events, task

HERE = Path(__file__).resolve().parent
TOKENS = json.loads((HERE / "tokens.json").read_text())
GROUP = 4
STAGES = json.loads(os.getenv("LOAD_STAGES", "[[60, 50], [60, 150], [60, 300]]"))  # [seconds, users]

_lock = threading.Lock()
_next = 0
_codes: dict[int, tuple[int, str]] = {}
_catalog: dict = {}
_samples: dict[tuple[str, str], list[float]] = defaultdict(list)
_failures: dict[tuple[str, str], int] = defaultdict(int)
_stage = {"name": "warmup"}


def _iso(minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


@events.request.add_listener
def _record(request_type, name, response_time, response_length, exception, **kw):
    kind = name[:1]
    if kind in ("R", "W"):
        key = (_stage["name"], kind)
        _samples[key].append(response_time)
        if exception:
            _failures[key] += 1


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))], 1)


@events.quitting.add_listener
def _summary(environment, **kw):
    out = {}
    for (stage, kind), vals in sorted(_samples.items()):
        out.setdefault(stage, {})["read" if kind == "R" else "write"] = {
            "requests": len(vals), "failures": _failures[(stage, kind)],
            "p50_ms": _pct(vals, 50), "p95_ms": _pct(vals, 95), "p99_ms": _pct(vals, 99), "max_ms": round(max(vals), 1)}
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "summary.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


class StagedShape(LoadTestShape):
    def tick(self):
        t = self.get_run_time()
        elapsed = 0
        for i, (secs, users) in enumerate(STAGES):
            elapsed += secs
            if t < elapsed:
                _stage["name"] = f"stage{i + 1}_{users}u"
                return users, 10
        return None


class Student(HttpUser):
    wait_time = between(1, 4)

    def on_start(self):
        global _next
        with _lock:
            me = TOKENS[_next % len(TOKENS)]
            idx = _next
            _next += 1
        self.client.headers["Authorization"] = f"Bearer {me['token']}"
        self.my_items: list[int] = []
        if not _catalog:
            self._load_catalog()
        group = idx // GROUP
        if idx % GROUP == 0:
            rest = random.choice(_catalog["restaurants"])
            r = self.client.post("/api/squads", name="S create squad", json={
                "name": f"Load squad {group}", "restaurant_source": "demo", "restaurant_id": str(rest),
                "join_deadline": _iso(240), "order_deadline": _iso(300)})
            sid = r.json()["id"]
            code = self.client.get(f"/api/squads/{sid}/invite", name="S invite").json()["joinCode"]
            with _lock:
                _codes[group] = (sid, code)
        else:
            for _ in range(100):
                if group in _codes:
                    break
                time.sleep(0.2)
            sid, code = _codes[group]
            self.client.post(f"/api/invites/code/{code}/join", name="S join squad")
        self.squad = sid
        self.restaurant = self.client.get(f"/api/squads/{sid}", name="S squad").json()["restaurant"]["id"]

    def _load_catalog(self):
        rests = self.client.get("/api/restaurants", params={"source": "demo"}, name="S catalog").json()["restaurants"]
        usable, items = [], {}
        for r in rests:
            if not r.get("isOpen", True):
                continue
            menu = self.client.get(f"/api/restaurants/demo/{r['id']}/menu", name="S catalog").json()
            plain = [i["id"] for c in menu["categories"] for i in c["items"]
                     if i.get("inStock", True) and not any(i["customizations"].get(k) for k in ("variantsV2", "addons", "variations"))]
            if len(plain) >= 3:
                usable.append(r["id"])
                items[str(r["id"])] = plain
        _catalog.update(restaurants=usable, items=items)

    # ------------------------------------------------------------ reads
    @task(3)
    def home(self):
        self.client.get("/api/home", name="R home")

    @task(3)
    def restaurants(self):
        self.client.get("/api/restaurants", params={"source": "demo", "sort": random.choice(["", "rating", "delivery"])},
                        name="R restaurants")

    @task(2)
    def menu(self):
        self.client.get(f"/api/restaurants/demo/{random.choice(_catalog['restaurants'])}/menu", name="R menu")

    @task(4)
    def squad(self):
        self.client.get(f"/api/squads/{self.squad}", name="R squad")

    @task(3)
    def cart(self):
        self.client.get(f"/api/squads/{self.squad}/cart", name="R squad cart")

    @task(1)
    def bill(self):
        self.client.get(f"/api/squads/{self.squad}/bill", name="R squad bill")

    @task(2)
    def my_squads(self):
        self.client.get("/api/squads", name="R my squads")

    @task(2)
    def notifications(self):
        self.client.get("/api/notifications", name="R notifications")

    @task(1)
    def messages(self):
        self.client.get(f"/api/squads/{self.squad}/messages", name="R messages")

    # ------------------------------------------------------------ writes
    @task(2)
    def add_item(self):
        if len(self.my_items) >= 4:
            item_id = self.my_items.pop(0)
            self.client.delete(f"/api/squads/{self.squad}/cart/{item_id}", name="W remove cart item")
            return
        item = random.choice(_catalog["items"][str(self.restaurant)])
        r = self.client.post(f"/api/squads/{self.squad}/cart", json={"item_id": str(item), "quantity": 1},
                             name="W add cart item")
        if r.ok:
            self.my_items.append(r.json()["id"])

    @task(1)
    def chat(self):
        self.client.post(f"/api/squads/{self.squad}/messages", json={"body": "on my way"}, name="W chat message")
