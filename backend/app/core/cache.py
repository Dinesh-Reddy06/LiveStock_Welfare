"""
Small in-process TTL caches that remove the two Supabase round-trips every
authenticated request used to pay.

Why this exists
---------------
`app/auth/dependencies.get_current_user` runs on essentially every endpoint
in this API, and it used to make two sequential network calls to Supabase
(token verification, then a `profiles` row read) before the endpoint's own
work even started. This project's Supabase instance is in `ap-southeast-2`
(Sydney); from India that is roughly 150-250 ms per round trip, so every API
call carried a ~300-500 ms floor, and a dashboard that fires three parallel
requests paid it six times.

Both results are safe to cache for a short, bounded time:

  * Token verification -- a Supabase access token is a JWT that is valid
    until its own `exp` regardless of what happens server-side, so caching
    "this token belongs to this user" until that `exp` (capped, see
    _MAX_TOKEN_TTL_SECONDS) is equivalent to verifying the JWT locally,
    which is the approach Supabase itself documents for backends.
  * The caller's `profiles` row -- short TTL, plus explicit invalidation on
    every write path (profile create/update, admin approve/reject), so a
    role or verification-status change is never served stale.

Deliberately in-process and dependency-free: this is a single-process
prototype backend, and adding Redis to shave a round trip would be exactly
the "unnecessary infrastructure" the rebuild brief warns against. Entries
are keyed and expired per item; nothing here persists across a restart.

Thread safety matters: `get_current_user` is a plain `def`, so FastAPI runs
it in Starlette's threadpool and several worker threads can touch these
caches at once.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import threading
import time
from typing import Any, Dict, Optional, Tuple

# A verified token is reused for at most this long, even if its own `exp` is
# further out. Bounds how long a just-revoked session could keep working.
_MAX_TOKEN_TTL_SECONDS = 600
# Safety margin so a token is never served from cache right as it expires.
_TOKEN_EXPIRY_SKEW_SECONDS = 30
# Fallback when a token's `exp` cannot be read at all.
_DEFAULT_TOKEN_TTL_SECONDS = 120

# Profile rows change rarely, and every write path invalidates explicitly —
# this TTL only bounds staleness from a change made outside this process
# (e.g. an edit straight in the Supabase dashboard).
_PROFILE_TTL_SECONDS = 60


class TTLCache:
    """Minimal thread-safe cache with a per-entry expiry timestamp."""

    def __init__(self) -> None:
        self._entries: Dict[str, Tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Tuple[bool, Any]:
        """Return (hit, value). `hit` distinguishes a cached `None` from a miss."""
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return False, None
            expires_at, value = entry
            if expires_at <= now:
                del self._entries[key]
                return False, None
            return True, value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        if ttl_seconds <= 0:
            return
        with self._lock:
            self._entries[key] = (time.monotonic() + ttl_seconds, value)
            # Opportunistic sweep so a long-running process doesn't accumulate
            # expired entries for tokens/users it will never see again.
            if len(self._entries) > 512:
                now = time.monotonic()
                self._entries = {k: v for k, v in self._entries.items() if v[0] > now}

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def invalidate_prefix(self, prefix: str) -> None:
        """Drop every entry whose key starts with `prefix` — used when one
        write can invalidate a whole family of derived entries."""
        with self._lock:
            for key in [k for k in self._entries if k.startswith(prefix)]:
                del self._entries[key]

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_token_cache = TTLCache()
_profile_cache = TTLCache()

# Reference-ish data that is read constantly and written rarely:
#   - `locations` rows, resolved by id (every alert, report and case list
#     needs them for display).
#   - an official's jurisdiction districts and the location ids inside them
#     (two Supabase queries that used to run on EVERY official endpoint).
# Both are invalidated explicitly by the code that writes them.
_lookup_cache = TTLCache()

_LOCATION_TTL_SECONDS = 300
_JURISDICTION_TTL_SECONDS = 120


def _token_key(token: str) -> str:
    """Never key on the raw token — a hash keeps credentials out of memory
    dumps and log output while still being a stable lookup key."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _token_ttl_seconds(token: str) -> float:
    """How long this token may be served from cache.

    Reads the JWT's `exp` claim WITHOUT verifying the signature. That is
    safe here because the claim is used only to shorten a cache lifetime —
    authentication itself still comes from the real Supabase Auth call whose
    result we are caching. A forged `exp` can only make the cache entry
    shorter-lived or fall back to the default; it can never authenticate
    anyone.
    """
    try:
        payload_segment = token.split(".")[1]
        padding = "=" * (-len(payload_segment) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload_segment + padding))
        exp = float(claims["exp"])
    except (IndexError, KeyError, ValueError, TypeError, binascii.Error, json.JSONDecodeError):
        return _DEFAULT_TOKEN_TTL_SECONDS
    remaining = exp - time.time() - _TOKEN_EXPIRY_SKEW_SECONDS
    return max(0.0, min(remaining, _MAX_TOKEN_TTL_SECONDS))


def get_cached_token_identity(token: str) -> Tuple[bool, Any]:
    """(hit, (user_id, email)) for a token already verified recently."""
    return _token_cache.get(_token_key(token))


def cache_token_identity(token: str, user_id: str, email: Optional[str]) -> None:
    _token_cache.set(_token_key(token), (user_id, email), _token_ttl_seconds(token))


def get_cached_profile(user_id: str) -> Tuple[bool, Any]:
    """(hit, profile_or_None). A cached `None` means "checked recently, this
    account genuinely has no profiles row" — worth caching because a
    freshly signed-up user hits /profiles/me repeatedly before finishing
    setup, and profile creation invalidates this entry anyway."""
    return _profile_cache.get(user_id)


def cache_profile(user_id: str, profile: Any) -> None:
    _profile_cache.set(user_id, profile, _PROFILE_TTL_SECONDS)


def invalidate_profile(user_id: str) -> None:
    """Call on every write to a `profiles` row so a role, address or
    verification-status change is visible on the caller's very next request."""
    _profile_cache.invalidate(user_id)


# ---------------------------------------------------------------------------
# Shared lookups
# ---------------------------------------------------------------------------


def get_cached_locations(location_ids) -> tuple:
    """(resolved, missing_ids) for a set of location ids.

    Values are raw `locations` rows. The single owner of this cache is
    geo_service.get_location_rows — go through that rather than calling this
    directly, so every caller shares one shape and one fetch.

    Safe to cache because a `locations` row is immutable once written
    (geo_service only ever inserts new rows, never mutates one). Returns the
    ids it could not serve so the caller can fetch exactly those.
    """
    resolved = {}
    missing = []
    for location_id in location_ids:
        hit, value = _lookup_cache.get(f"location:{location_id}")
        if hit:
            resolved[location_id] = value
        else:
            missing.append(location_id)
    return resolved, missing


def cache_locations(locations_by_id) -> None:
    for location_id, location in locations_by_id.items():
        _lookup_cache.set(f"location:{location_id}", location, _LOCATION_TTL_SECONDS)


def get_cached_jurisdiction(official_id: str) -> Tuple[bool, Any]:
    """(hit, location_ids_or_None) — `None` means "unscoped official"."""
    return _lookup_cache.get(f"jurisdiction:{official_id}")


def cache_jurisdiction(official_id: str, location_ids) -> None:
    _lookup_cache.set(f"jurisdiction:{official_id}", location_ids, _JURISDICTION_TTL_SECONDS)


def invalidate_jurisdictions() -> None:
    """Called when a new location is created: an existing jurisdiction's set
    of location ids may now be incomplete. Cheaper and safer than trying to
    work out which officials are affected."""
    _lookup_cache.invalidate_prefix("jurisdiction:")


def clear_all() -> None:
    """Drop every cached entry — used by tests, never in request handling."""
    _token_cache.clear()
    _profile_cache.clear()
    _lookup_cache.clear()
