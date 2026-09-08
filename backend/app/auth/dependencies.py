"""
FastAPI auth dependencies.

Flow: the React frontend authenticates directly against Supabase Auth and
sends the resulting JWT as `Authorization: Bearer <token>` on every request.
`get_current_user` verifies that token against Supabase Auth (server-side,
using the admin client) and attaches the matching `profiles` row, if one
exists. Role checks happen here in Python, not via RLS — see
app/core/supabase_client.py for why.

PERFORMANCE — why this is a plain `def` and why it caches
---------------------------------------------------------
`get_current_user` (and `require_profile`/`require_role`, both built on it)
runs on essentially every authenticated request in this application, and the
Supabase Python SDK is synchronous.

Two separate problems, two separate fixes, both of which must stay in place:

1. BLOCKING THE EVENT LOOP. Declaring this `async def` while calling a
   blocking client inside it would freeze uvicorn's single shared event loop
   for every other concurrent request. FastAPI's documented answer is a
   plain `def`, which it runs in Starlette's threadpool instead. That is why
   nothing here is `async` — do not "modernize" it back.

2. THE ROUND TRIPS THEMSELVES. Fix 1 stopped one slow request from freezing
   the others, but every request still paid two sequential network calls to
   Supabase (token verification, then a `profiles` read) before its own work
   began — a ~300-500 ms floor on every single API call from India to this
   project's Sydney instance. Both results are now served from a short-lived
   in-process cache (app/core/cache.py), so a warm request makes ZERO
   Supabase calls before reaching its endpoint. Every write to a `profiles`
   row invalidates that user's entry (see profile_service and
   verification_service), so a role or verification-status change is never
   served stale.
"""
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import cache
from app.core.supabase_client import get_supabase_admin
from app.models.profile import Profile
from app.services import profile_service

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    user_id: str
    email: Optional[str]
    profile: Optional[Profile]


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> AuthenticatedUser:
    """Verify the bearer token and load the caller's profile, if any.

    Deliberately does NOT require a profile to exist — a freshly signed-up
    user is authenticated (has a valid Supabase Auth session) before they
    necessarily have a `profiles` row. Endpoints that need a profile should
    depend on `require_profile` or `require_role` instead.
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")

    token = credentials.credentials
    user_id, email = _resolve_token_identity(token)
    return AuthenticatedUser(user_id=user_id, email=email, profile=_resolve_profile(user_id))


def _resolve_token_identity(token: str) -> tuple:
    """(user_id, email) for a bearer token — from cache when this token was
    already verified recently, otherwise from a real Supabase Auth call."""
    hit, cached = cache.get_cached_token_identity(token)
    if hit:
        return cached

    supabase = get_supabase_admin()
    try:
        auth_response = supabase.auth.get_user(token)
    except Exception as exc:  # noqa: BLE001 - any auth-client failure means "not authenticated"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        ) from exc

    user = getattr(auth_response, "user", None)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    cache.cache_token_identity(token, user.id, user.email)
    return user.id, user.email


def _resolve_profile(user_id: str) -> Optional[Profile]:
    """The caller's `profiles` row, or None if they have not created one yet.

    Served from the short-lived profile cache when warm. A cached `None` is
    a real answer ("checked recently, no row"), not a miss — profile
    creation invalidates the entry, so the retry flow still sees its new row
    immediately.

    Always routed through `profile_service.row_to_profile` rather than
    `Profile(**row)`: the raw row has no `address` key (address lives on the
    joined `locations` row), so constructing directly would silently produce
    `address=None` on every request that touches this dependency.
    """
    hit, cached = cache.get_cached_profile(user_id)
    if hit:
        return cached

    supabase = get_supabase_admin()
    profile_row = supabase.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    profile = profile_service.row_to_profile(profile_row.data) if profile_row and profile_row.data else None
    cache.cache_profile(user_id, profile)
    return profile


def require_profile(
    current: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Require that a `profiles` row already exists for this authenticated user."""
    if current.profile is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No profile exists yet for this account. Call POST /profiles/me first.",
        )
    return current


# PHASE 2 (2026), item 5: "APPROVED" (a Vet/Para-Vet/Official an ADMIN has
# reviewed) and "ACTIVE" (Farmer/Admin -- no verification step at all) are
# the only two statuses that get through require_role below. "PENDING" and
# "REJECTED" fail here, at the single dependency every role-gated
# dashboard/case/professional-write endpoint already depends on (see
# app/routers/*.py) -- this is a backend/authorization-layer block, not a
# frontend nicety ("Enforce ... in backend/database authorization and
# frontend route guards. Do not rely only on hidden frontend navigation.").
_ACCESS_GRANTED_STATUSES = ("ACTIVE", "APPROVED")


def require_role(*allowed_roles: str):
    """Dependency factory: require an existing, verification-cleared profile
    with one of the given roles.

    A PENDING or REJECTED professional never satisfies this, even if their
    role matches -- see _ACCESS_GRANTED_STATUSES above. Every router in this
    project that guards a role-specific dashboard/case-management/write
    endpoint already depends on `require_role`, so this one change is what
    "no dashboard access until approved" means at the API level, without
    needing to touch each router individually.
    """

    def _checker(current: AuthenticatedUser = Depends(require_profile)) -> AuthenticatedUser:
        if current.profile.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of roles {allowed_roles}.",
            )
        if current.profile.verification_status not in _ACCESS_GRANTED_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Your account verification is pending. Your submitted documents are under "
                    "review. You will be able to access the platform once your account is approved."
                    if current.profile.verification_status == "PENDING"
                    else "Your professional verification was not approved. You do not have access to this feature."
                ),
            )
        return current

    return _checker


# PHASE 2 (2026), item 6: ADMIN is a real, separate role -- never OFFICIAL,
# never self-selectable at signup (see app/models/profile.py's ADMIN_ROLE
# note) -- used to gate the entire admin verification API
# (app/routers/admin.py). ADMIN accounts are always "ACTIVE" (provisioned
# directly, never through the PENDING/APPROVED signup flow), so this is
# just require_role("ADMIN") under a clearer name at the call site.
require_admin = require_role("ADMIN")
