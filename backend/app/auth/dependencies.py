"""
FastAPI auth dependencies.

Flow: the React frontend authenticates directly against Supabase Auth and
sends the resulting JWT as `Authorization: Bearer <token>` on every request.
`get_current_user` verifies that token against Supabase Auth (server-side,
using the admin client) and attaches the matching `profiles` row, if one
exists. Role checks happen here in Python, not via RLS — see
app/core/supabase_client.py for why.
"""
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.supabase_client import get_supabase_admin
from app.models.profile import Profile

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthenticatedUser:
    user_id: str
    email: Optional[str]
    profile: Optional[Profile]


async def get_current_user(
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

    profile_row = supabase.table("profiles").select("*").eq("id", user.id).maybe_single().execute()
    profile = Profile(**profile_row.data) if profile_row and profile_row.data else None

    return AuthenticatedUser(user_id=user.id, email=user.email, profile=profile)


async def require_profile(
    current: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    """Require that a `profiles` row already exists for this authenticated user."""
    if current.profile is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No profile exists yet for this account. Call POST /profiles/me first.",
        )
    return current


def require_role(*allowed_roles: str):
    """Dependency factory: require an existing profile with one of the given roles."""

    async def _checker(current: AuthenticatedUser = Depends(require_profile)) -> AuthenticatedUser:
        if current.profile.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of roles {allowed_roles}.",
            )
        return current

    return _checker
