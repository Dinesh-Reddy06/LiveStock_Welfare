"""
FastAPI auth dependencies.

Flow: the React frontend authenticates directly against Supabase Auth and
sends the resulting JWT as `Authorization: Bearer <token>` on every request.
`get_current_user` verifies that token against Supabase Auth (server-side,
using the admin client) and attaches the matching `profiles` row, if one
exists. Role checks happen here in Python, not via RLS — see
app/core/supabase_client.py for why.

FINAL REMAINING FIXES pass (issue #1, global slow loading): `get_current_user`
makes two blocking, synchronous network calls (Supabase Auth token
verification, then a `profiles` row fetch) -- and it (or `require_profile`/
`require_role`, both built on it) runs on essentially every authenticated
request in the entire application. It was previously declared `async def`
and called those blocking clients directly with no `await` and no thread
offload, which -- under uvicorn's single shared event loop -- blocked the
ENTIRE server for every other concurrent request for the duration of those
two round trips, on every single API call, everywhere, all the time. That's
a far bigger and more universal cause of "everything is slow" than any one
feature (weather included): a previous pass fixed weather's own blocking
calls, and the app was still slow everywhere, precisely because this -- the
one dependency almost every endpoint runs before its own logic -- was never
fixed.
FastAPI's documented, standard answer for a dependency (or path operation)
that calls a blocking, non-async-aware library is to declare it as a plain
`def` instead of `async def`: FastAPI then runs it in Starlette's external
thread pool automatically, so the blocking work no longer runs on the event
loop at all, and other requests are never held hostage behind it. No
verification logic changes below -- same real Supabase Auth check, same
real profile lookup, only the function's own `async`/`await` keywords
change, here and at every router call site that has no genuine `await` of
its own (see routers/*.py).
"""
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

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

    supabase = get_supabase_admin()
    try:
        auth_response = supabase.auth.get_user(credentials.credentials)
    except Exception as exc:  # noqa: BLE001 - any auth-client failure means "not authenticated"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        ) from exc

    user = getattr(auth_response, "user", None)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

    # PHASE 1 BUG FIX (root cause of "address disappears after logout/login
    # or refresh" -- see profile_service.row_to_profile's docstring for the
    # full explanation): this used to build `Profile(**profile_row.data)`
    # directly from the raw row, which has no `address` key -- silently
    # producing `address=None` on every request that goes through this
    # dependency (i.e. every GET /profiles/me, and `current.profile`
    # everywhere else). Routing through the same row_to_profile() helper
    # profile_service already uses after create/update makes this endpoint
    # (and everything else keyed off `current.profile`) resolve the address
    # the same way every time.
    profile_row = supabase.table("profiles").select("*").eq("id", user.id).maybe_single().execute()
    profile = profile_service.row_to_profile(profile_row.data) if profile_row and profile_row.data else None

    return AuthenticatedUser(user_id=user.id, email=user.email, profile=profile)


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
