"""Prepare a load-test database: N registered students (default 10,000), a
realistic notification history, and short-lived JWTs for the users Locust
will drive. Run with the BACKEND's virtualenv, against a NON-production DB:

    cd backend
    $env:DATABASE_URL = "postgresql+psycopg://.../campal_load"; $env:SECRET_KEY = "<same as the API under test>"
    .venv\\Scripts\\python.exe ..\\loadtest\\prepare.py --users 10000 --tokens 600

Users are fictional (loadtest-<n>@campal.test). Never run against production.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from sqlalchemy import insert, select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.core.time import utcnow  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import Campus, Notification, User  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=10_000)
    ap.add_argument("--tokens", type=int, default=600)
    ap.add_argument("--notifications-per-user", type=int, default=20)
    ap.add_argument("--out", default=str(Path(__file__).with_name("tokens.json")))
    a = ap.parse_args()
    if get_settings().environment == "production":
        sys.exit("refusing to run against ENVIRONMENT=production")

    with SessionLocal() as db:
        campus_id = db.scalar(select(Campus.id).order_by(Campus.id))
        existing = db.scalar(select(User.id).where(User.email == "loadtest-0@campal.test"))
        if existing is None:
            pw = hash_password(os.getenv("LOADTEST_PASSWORD", "loadtest-password"))
            now = utcnow()
            rows = [{"email": f"loadtest-{i}@campal.test", "name": f"Load Student {i}", "password_hash": pw,
                     "campus_id": campus_id, "food_preferences": [], "is_admin": False, "is_demo": False,
                     "mute_non_essential": False, "created_at": now} for i in range(a.users)]
            for k in range(0, len(rows), 2000):
                db.execute(insert(User), rows[k:k + 2000])
            db.commit()
            ids = list(db.scalars(select(User.id).where(User.email.like("loadtest-%@campal.test"))))
            notes = []
            for uid in ids:
                for j in range(a.notifications_per_user):
                    notes.append({"user_id": uid, "type": "order_status", "title": f"Past update {j}", "body": None,
                                  "link": None, "is_essential": False,
                                  "read_at": now if random.random() < 0.8 else None,
                                  "created_at": now - timedelta(hours=j * 7)})
                if len(notes) >= 20_000:
                    db.execute(insert(Notification), notes)
                    notes = []
            if notes:
                db.execute(insert(Notification), notes)
            db.commit()
            print(f"created {len(ids)} users and {len(ids) * a.notifications_per_user} notifications")
        ids = list(db.scalars(select(User.id).where(User.email.like("loadtest-%@campal.test")).order_by(User.id).limit(a.tokens)))
    Path(a.out).write_text(json.dumps([{"id": i, "token": create_access_token(i)} for i in ids]))
    print(f"wrote {len(ids)} tokens to {a.out}")


if __name__ == "__main__":
    main()
