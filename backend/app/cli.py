"""Operational commands, used by Docker and the deploy workflow.

    python -m app.cli wait-db            wait until the database accepts connections
    python -m app.cli check-config       fail if production/staging config is unsafe
    python -m app.cli check-migrations   fail if a PENDING migration is destructive
    python -m app.cli pending-migrations print revisions not yet applied

A destructive migration (dropping tables/columns, narrowing columns, deleting
or rewriting data) is never applied automatically: the deploy stops, and a
person reviews it and either marks the revision with ``REVIEWED_DESTRUCTIVE =
"why it's safe"`` or runs it by hand after a backup (see docs/RUNBOOK.md).
"""
from __future__ import annotations

import ast
import os
import re
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DESTRUCTIVE = [
    (r"\bdrop_table\b", "drops a table"),
    (r"\bdrop_column\b", "drops a column"),
    (r"\bdrop_constraint\b", "drops a constraint"),
    (r"\brename_table\b|new_column_name", "renames a table/column (breaks the running release)"),
    (r"alter_column\([^)]*(type_|nullable\s*=\s*False)", "changes a column type or makes it NOT NULL"),
    (r"(?i)\b(DELETE\s+FROM|TRUNCATE|DROP\s+(TABLE|COLUMN|SCHEMA)|UPDATE\s+\w+\s+SET)\b", "deletes or rewrites data"),
]


def _db_url() -> str:
    from app.core.config import get_settings

    return os.getenv("MIGRATION_DATABASE_URL") or get_settings().database_url


def wait_db(timeout: float = 60) -> int:
    from sqlalchemy import create_engine, text

    engine = create_engine(_db_url(), pool_pre_ping=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            with engine.connect() as c:
                c.execute(text("SELECT 1"))
            print("database is reachable")
            return 0
        except Exception as exc:  # noqa: BLE001
            if time.monotonic() > deadline:
                print(f"database not reachable after {timeout:.0f}s: {type(exc).__name__}", file=sys.stderr)
                return 1
            time.sleep(2)


def check_config() -> int:
    from app.core.config import get_settings

    s = get_settings()
    problems = s.problems()
    for p in problems:
        print(f"config error: {p}", file=sys.stderr)
    if not problems:
        print(f"configuration OK for environment={s.environment}")
    return 1 if problems else 0


def _pending():
    from alembic.config import Config
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    with create_engine(_db_url()).connect() as conn:
        current = MigrationContext.configure(conn).get_current_heads()
    pending = []
    for rev in script.walk_revisions("base", "heads"):  # newest first
        if rev.revision in current:
            break
        pending.append(rev)
    return list(reversed(pending))


def _upgrade_source(path: str) -> tuple[str, str | None]:
    src = Path(path).read_text(encoding="utf-8")
    tree = ast.parse(src)
    reviewed = None
    body = ""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "upgrade":
            body = ast.get_source_segment(src, node) or ""
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "REVIEWED_DESTRUCTIVE" for t in node.targets):
            reviewed = ast.literal_eval(node.value)
    return body, reviewed


def destructive_findings(path: str) -> tuple[list[str], str | None]:
    body, reviewed = _upgrade_source(path)
    return [why for pat, why in DESTRUCTIVE if re.search(pat, body)], reviewed


def check_migrations() -> int:
    pending = _pending()
    if not pending:
        print("no pending migrations")
        return 0
    blocked = False
    for rev in pending:
        found, reviewed = destructive_findings(rev.path)
        if found and not reviewed:
            blocked = True
            print(f"BLOCKED {rev.revision} ({rev.doc.splitlines()[0]}): " + "; ".join(found), file=sys.stderr)
        elif found:
            print(f"reviewed  {rev.revision}: {reviewed}")
        else:
            print(f"additive  {rev.revision}: {rev.doc.splitlines()[0]}")
    if blocked:
        print("Destructive migrations are never applied automatically. See docs/RUNBOOK.md "
              "('Destructive migrations').", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "wait-db":
        return wait_db(float(argv[2]) if len(argv) > 2 else 60)
    if cmd == "check-config":
        return check_config()
    if cmd == "check-migrations":
        return check_migrations()
    if cmd == "pending-migrations":
        for rev in _pending():
            print(rev.revision)
        return 0
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv))
