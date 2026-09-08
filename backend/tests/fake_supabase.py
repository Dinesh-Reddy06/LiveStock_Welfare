"""
A minimal in-memory fake of the `supabase-py` client, used ONLY by tests in
this directory to exercise the service-layer logic (authorization rules,
claim race-condition guard, status transitions, phone-number gating, media
upload validation) without a real database or network access.

This is not a general PostgREST emulator — it supports exactly the query
shapes this backend actually issues (see the grep-able `.table(...)` calls
across app/services/*.py). If a service function starts using a new query
shape, this fake needs a matching small addition, the same way the
frontend's `/tmp/tscheck`-style shims are extended when a new import shows
up (documented in the project's own verification notes, not shipped as
production code).
"""
from __future__ import annotations

import re
import uuid
import os
import sys
from copy import deepcopy
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class FakeResult:
    def __init__(self, data, count=None):
        self.data = data
        self.count = count


class _Query:
    def __init__(self, store: "FakeSupabase", table: str):
        self._store = store
        self._table = table
        self._op = None
        self._payload = None
        self._filters = []  # list of (kind, col, val)
        self._select_cols = "*"
        self._single = False
        self._order_col = None
        self._order_desc = False
        self._limit = None
        self._count_mode = None

    # -- filter builders ---------------------------------------------------
    def select(self, cols="*", count=None):
        self._op = self._op or "select"
        self._select_cols = cols
        self._count_mode = count
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def is_(self, col, val):
        self._filters.append(("is", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, vals))
        return self

    def ilike(self, col, pattern):
        self._filters.append(("ilike", col, pattern))
        return self

    def gte(self, col, val):
        self._filters.append(("gte", col, val))
        return self

    def order(self, col, desc=False):
        self._order_col = col
        self._order_desc = desc
        return self

    def maybe_single(self):
        self._single = True
        return self

    def limit(self, count):
        self._limit = count
        return self

    # -- execution -----------------------------------------------------
    def _matches(self, row):
        for kind, col, val in self._filters:
            if kind == "eq" and row.get(col) != val:
                return False
            if kind == "is":
                is_null = row.get(col) is None
                if val == "null" and not is_null:
                    return False
                if val != "null" and is_null:
                    return False
            if kind == "in" and row.get(col) not in val:
                return False
            if kind == "gte":
                # ISO 8601 timestamps sort correctly as plain strings, which
                # is the only kind of `.gte()` this backend issues.
                row_val = row.get(col)
                if row_val is None or row_val < val:
                    return False
            if kind == "ilike":
                # Only the shape this backend actually issues: a SQL LIKE
                # pattern using '%' wildcards, matched case-insensitively
                # (Postgres ILIKE semantics) -- e.g. "prefix%" / "%substr%".
                # re.escape leaves '%'/'_' alone (they aren't regex-special),
                # so split on them first and escape only the literal parts.
                row_val = row.get(col)
                if row_val is None:
                    return False
                pattern = "".join(
                    ".*" if ch == "%" else "." if ch == "_" else re.escape(ch) for ch in val
                )
                if not re.match(f"^{pattern}$", row_val, re.IGNORECASE | re.DOTALL):
                    return False
        return True

    def execute(self):
        # Record every query so tests can assert on round-trip COUNT, not
        # just on results -- that is how the "no N+1" and "served from
        # cache" guarantees in app/core/cache.py are actually verified.
        self._store.query_log.append((self._table, self._op or "select"))
        table_rows = self._store.tables.setdefault(self._table, [])

        if self._op == "insert":
            rows = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for row in rows:
                new_row = dict(row)
                new_row.setdefault("id", str(uuid.uuid4()))
                if self._table == "health_reports":
                    new_row.setdefault("status", "NEW")
                    new_row.setdefault("assigned_vet_id", None)
                    new_row.setdefault("created_at", _now())
                    new_row.setdefault("updated_at", _now())
                if self._table == "alerts":
                    new_row.setdefault("created_at", _now())
                    new_row.setdefault("updated_at", _now())
                if self._table in ("report_media", "verification_documents"):
                    new_row.setdefault("uploaded_at", _now())
                if self._table in ("case_updates", "symptoms", "locations", "animals", "herds", "profiles"):
                    new_row.setdefault("created_at", _now())
                if self._table in ("vaccination_records", "treatment_records", "facilities"):
                    new_row.setdefault("created_at", _now())
                if self._table == "diagnostic_referrals":
                    new_row.setdefault("status", "REQUESTED")
                    new_row.setdefault("requested_at", _now())
                    new_row.setdefault("updated_at", _now())
                if self._table == "case_escalations":
                    new_row.setdefault("status", "OPEN")
                    new_row.setdefault("created_at", _now())
                    new_row.setdefault("updated_at", _now())
                if self._table == "notifications":
                    new_row.setdefault("is_read", False)
                    new_row.setdefault("created_at", _now())
                    new_row.setdefault("related_report_id", None)
                    new_row.setdefault("related_alert_id", None)
                table_rows.append(new_row)
                inserted.append(deepcopy(new_row))
            return FakeResult(inserted)

        if self._op == "update":
            updated = []
            for row in table_rows:
                if self._matches(row):
                    row.update(self._payload)
                    if self._table in ("health_reports", "alerts"):
                        row["updated_at"] = _now()
                    updated.append(deepcopy(row))
            return FakeResult(updated)

        if self._op == "delete":
            remaining = [r for r in table_rows if not self._matches(r)]
            removed_count = len(table_rows) - len(remaining)
            self._store.tables[self._table] = remaining
            return FakeResult([{"deleted": removed_count}])

        # select
        matched = [deepcopy(r) for r in table_rows if self._matches(r)]

        # Only join shape this backend actually uses: report_symptoms
        # embedding symptoms(...). Any plain columns requested alongside the
        # join (e.g. "report_id,symptoms(code)") are carried through too —
        # not just the embedded object — since callers group by them.
        if self._table == "report_symptoms" and "symptoms(" in self._select_cols:
            plain_cols = [c.strip() for c in self._select_cols.split(",") if c.strip() and "(" not in c]
            joined = []
            for row in matched:
                symptom = next(
                    (s for s in self._store.tables.get("symptoms", []) if s["id"] == row.get("symptom_id")),
                    None,
                )
                out = {col: row.get(col) for col in plain_cols}
                out["symptoms"] = (
                    {"code": symptom["code"], "severity_weight": symptom["severity_weight"]} if symptom else None
                )
                joined.append(out)
            matched = joined

        if self._order_col:
            matched.sort(key=lambda r: r.get(self._order_col) or "", reverse=self._order_desc)

        total_count = len(matched) if self._count_mode == "exact" else None

        if self._limit is not None:
            matched = matched[: self._limit]

        if self._single:
            return FakeResult(matched[0] if matched else None, count=total_count)
        return FakeResult(matched, count=total_count)


class _StorageBucket:
    def __init__(self, store: "FakeSupabase", bucket: str):
        self._store = store
        self._bucket = bucket

    def upload(self, path, file, file_options=None):
        self._store.storage_objects[(self._bucket, path)] = file
        return {"path": path}

    def download(self, path):
        # PHASE 2 (2026): the admin verification dashboard reads document
        # bytes back directly (never a signed URL -- see
        # verification_service.get_document_content), the same call shape
        # `supabase-py`'s real storage client exposes.
        if (self._bucket, path) not in self._store.storage_objects:
            raise RuntimeError(f"No such object: {path}")
        return self._store.storage_objects[(self._bucket, path)]

    def create_signed_url(self, path, expires_in):
        if (self._bucket, path) not in self._store.storage_objects:
            raise RuntimeError(f"No such object: {path}")
        return {"signedURL": f"https://fake.local/storage/{self._bucket}/{path}?ttl={expires_in}"}

    def remove(self, paths):
        for path in paths:
            self._store.storage_objects.pop((self._bucket, path), None)


class _Storage:
    def __init__(self, store: "FakeSupabase"):
        self._store = store

    def from_(self, bucket):
        return _StorageBucket(self._store, bucket)


class _FakeAuthUser:
    def __init__(self, id: str, email: str):
        self.id = id
        self.email = email


class _FakeCreateUserResponse:
    def __init__(self, user: _FakeAuthUser):
        self.user = user


class _FakeAuthAdmin:
    """Minimal fake of `supabase.auth.admin`, covering only the two calls
    scripts/seed_demo_surveillance_data.py's synthetic-identity scenario
    uses: create_user (returns a real, unique fake user id) and list_users
    (used as its idempotent-retry fallback if create_user ever raises)."""

    def __init__(self):
        self._users: list[_FakeAuthUser] = []

    def create_user(self, payload: dict) -> _FakeCreateUserResponse:
        user = _FakeAuthUser(id=str(uuid.uuid4()), email=payload["email"])
        self._users.append(user)
        return _FakeCreateUserResponse(user)

    def list_users(self) -> list[_FakeAuthUser]:
        return list(self._users)


class _FakeAuth:
    def __init__(self):
        self.admin = _FakeAuthAdmin()


class FakeSupabase:
    """Drop-in replacement for `get_supabase_admin()`'s return value."""

    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        # (table, op) for every query issued against this store — see
        # _Query.execute.
        self.query_log: list[tuple] = []
        self.storage_objects: dict[tuple, bytes] = {}
        self.storage = _Storage(self)
        self.auth = _FakeAuth()
        # The backend keeps small in-process caches (auth identities,
        # profiles, `locations` rows, official jurisdictions -- see
        # app/core/cache.py). They are keyed by id, and every test builds a
        # fresh store with freshly generated ids, so a row cached during an
        # earlier test could otherwise be served to a later one that never
        # seeded it. Constructing a new fake IS the start of a new test, so
        # this is the natural place to reset them -- no per-test-file setUp
        # change needed, and it works under both pytest and
        # `python -m unittest`.
        cache.clear_all()

    def table(self, name):
        return _Query(self, name)

    def seed(self, table: str, rows: list[dict]):
        self.tables.setdefault(table, []).extend(deepcopy(rows))

    def queries_against(self, table: str) -> int:
        """How many queries have been issued against `table` so far."""
        return sum(1 for logged_table, _ in self.query_log if logged_table == table)

    def reset_query_log(self) -> None:
        self.query_log.clear()
