"""
Data-access layer for `profiles`. Kept separate from the router so the HTTP
concerns (status codes, request/response shapes) stay out of the DB logic.

FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): a profile's address is
now free-text (village/block/district/state) the caller enters for
themselves, never a dropdown built from other users' saved locations. Each
profile owns exactly one dedicated `locations` row, created once at signup
— see app/services/geo_service.py's module note on why this is safe (no
address is ever matched/reused across callers).

PHASE 1 (2026), items 3/7/9/10 ("prototype location rule"): a registered
address is captured exactly ONCE, here in create_profile, and is
DISPLAY-ONLY from then on -- update_profile below no longer accepts (or
touches) it at all. A Vet/Para-Vet explicitly registers one primary
district + 1-5 service-area villages, and an Official explicitly registers
one jurisdiction district + department/designation, all at signup time
(see geo_service.register_vet_coverage/register_official_jurisdiction) --
this replaced the previous pass's "auto-fold their own address's district
into coverage, additively" behavior, which no longer exists.

PHASE 2 (2026), items 1/4/5 (professional verification): create_profile now
also sets `verification_status` -- "ACTIVE" immediately for FARMER (and for
ADMIN, which is never created through this path at all -- see
app/models/profile.py's ADMIN_ROLE note), "PENDING" for VETERINARIAN/
PARA_VET/OFFICIAL. Moving a PENDING account to APPROVED/REJECTED is an
ADMIN-only action that lives in app/services/verification_service.py, never
here -- this module only ever sets the INITIAL status at signup.
"""
from typing import Optional

from app.core import cache
from app.core.supabase_client import get_supabase_admin
from app.models.profile import PROFESSIONAL_ROLES, Profile, ProfileCreate, ProfileUpdate
from app.services import geo_service


def row_to_profile(row: dict) -> Profile:
    """Build a `Profile` from a raw `profiles` row, joining in the resolved
    address via `location_id` (the `profiles` table itself has no `address`
    column -- only the FK).

    PHASE 1 BUG FIX (root cause of "address disappears after logout/login or
    refresh"): this used to be a private helper (`_to_profile`) called only
    from `create_profile`/`update_profile` below. `app/auth/dependencies.py`
    (`get_current_user`, which backs GET /profiles/me and every other
    endpoint's `current.profile`) built its own `Profile` directly from the
    raw row via `Profile(**row)` instead of going through this join -- since
    the row has no `address` key, pydantic silently defaulted it to `None`.
    The result: POST /profiles/me (signup) returned a fully-populated
    address (it went through this function), but every subsequent read of
    the SAME profile -- GET /profiles/me on refresh, and the profile loaded
    right after login -- came back with `address: null`, even though
    `location_id` and the underlying `locations` row were both saved
    correctly. The data was never lost; it just wasn't being read back
    consistently. Fixing `get_current_user` to call this same function (see
    app/auth/dependencies.py) is the actual fix -- not a frontend
    workaround."""
    address = geo_service.get_location(row.get("location_id"))
    role = row["role"]

    # PHASE 1: registered-once, display-only coverage fields (item 3/7/9/10)
    # -- read back from the same tables the one-time registration wrote to
    # (see geo_service.register_vet_coverage/register_official_jurisdiction),
    # never from an editable profile column.
    primary_district: Optional[str] = None
    service_areas: list = []
    if role in ("VETERINARIAN", "PARA_VET"):
        primary_district = geo_service.get_primary_district(role, row["id"])
        service_areas = geo_service.get_service_area_villages(row["id"])
    elif role == "OFFICIAL":
        primary_district = geo_service.get_primary_district(role, row["id"])

    return Profile(
        id=row["id"],
        full_name=row["full_name"],
        role=role,
        preferred_language=row["preferred_language"],
        location_id=row.get("location_id"),
        address=address,
        phone_number=row.get("phone_number"),
        primary_district=primary_district,
        service_areas=service_areas,
        department=row.get("department"),
        designation=row.get("designation"),
        professional_id_number=row.get("professional_id_number"),
        # The person's own pin (farm / clinic base). Read defensively: these
        # columns were added in the structured-geography migration, so a
        # cached or older row shape must not break profile reads.
        latitude=row.get("latitude"),
        longitude=row.get("longitude"),
        coordinate_precision=row.get("coordinate_precision"),
        verification_status=row.get("verification_status") or "ACTIVE",
        rejection_reason=row.get("rejection_reason"),
        email=row.get("email"),
        created_at=row.get("created_at"),
    )


def get_profile(user_id: str) -> Optional[Profile]:
    supabase = get_supabase_admin()
    result = supabase.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    if result and result.data:
        return row_to_profile(result.data)
    return None


def create_profile(user_id: str, payload: ProfileCreate, email: Optional[str] = None) -> Profile:
    """Create the profile row for an already-authenticated Supabase Auth user.

    Idempotent: if a profile already exists for this user (e.g. the frontend
    retried after a network blip), returns the existing row instead of
    erroring — this matters for the defensive signup-retry flow on the
    frontend (see frontend/src/pages/FinishSetupPage.tsx).

    PHASE 2 (2026), items 1/4/5: `email` is the caller's own, already-
    verified Supabase Auth email (passed down from app/routers/profiles.py,
    which reads it off the verified bearer token) -- stored denormalized on
    the row purely for admin-dashboard display (see verification_service
    .list_applications); it is never used for authentication. FARMER always
    starts (and stays) "ACTIVE" -- immediate access, no verification step.
    VETERINARIAN/PARA_VET/OFFICIAL start "PENDING": the auth identity and
    profile row both exist, but require_role (app/auth/dependencies.py)
    blocks every role-gated dashboard endpoint until an ADMIN approves them.
    """
    existing = get_profile(user_id)
    if existing is not None:
        return existing

    location_id = geo_service.get_or_create_location(payload.address)
    verification_status = "PENDING" if payload.role in PROFESSIONAL_ROLES else "ACTIVE"

    supabase = get_supabase_admin()
    row = {
        "id": user_id,
        "full_name": payload.full_name,
        "role": payload.role,
        "preferred_language": payload.preferred_language,
        "location_id": location_id,
        # WHERE THIS PERSON IS: a farmer's farm, or a vet/para-vet's clinic
        # or base. Deliberately on the profile and not on the `locations` row
        # above, which is shared by everyone in the village — writing a
        # personal pin there would mean the next farmer to register
        # overwrote it. USER_PINNED outranks every geocoded tier: a human who
        # dropped a marker on their own farm knows better than any geocoder,
        # and the resolution ladder must never overwrite one.
        "latitude": payload.address.latitude,
        "longitude": payload.address.longitude,
        "coordinate_precision": "USER_PINNED" if payload.address.latitude is not None else None,
        "phone_number": payload.phone_number,
        "department": payload.department,
        "designation": payload.designation,
        "professional_id_number": payload.professional_id_number,
        "verification_status": verification_status,
        "email": email,
    }
    result = supabase.table("profiles").insert(row).execute()
    if not result.data:
        raise RuntimeError("Failed to create profile row")

    # The auth dependency caches "this user has no profile yet"; drop that so
    # the very next request sees the row we just created.
    cache.invalidate_profile(user_id)

    # PHASE 1 (items 3/7/9/10): coverage is registered exactly ONCE, right
    # here, at profile creation -- ProfileCreate's own validator already
    # guaranteed the right fields are present for this role (see
    # app/models/profile.py). There is deliberately no equivalent call from
    # update_profile below any more: a registered service area/jurisdiction
    # is never editable after signup ("prototype location rule").
    if payload.role in ("VETERINARIAN", "PARA_VET"):
        # Structured entries (name + gazetteer id) rather than bare names:
        # the id is what case eligibility is matched on. ProfileCreate's
        # validator has already reconciled the two input shapes into this
        # one list, so there is no branch to make here.
        geo_service.register_vet_coverage(
            user_id, payload.primary_district, payload.service_area_villages
        )
    elif payload.role == "OFFICIAL":
        geo_service.register_official_jurisdiction(user_id, payload.primary_district)

    return row_to_profile(result.data[0])


def update_profile(user_id: str, payload: ProfileUpdate) -> Profile:
    """Update the caller's own profile -- name, language and phone only.

    PHASE 1 (item 3, "prototype location rule"): address, and (for
    Vet/Para-Vet/Official) service areas/jurisdiction, are registered once
    at signup and are never touched here any more -- `ProfileUpdate` no
    longer even accepts them (see its docstring), so there is nothing left
    for this function to re-point/re-register.

    `role` is intentionally not editable here — see ProfileUpdate. Callers
    are expected to have already confirmed a profile exists (the router
    depends on `require_profile`), so this raises if the row is somehow
    missing rather than silently creating one.
    """
    supabase = get_supabase_admin()
    existing_row = supabase.table("profiles").select("*").eq("id", user_id).maybe_single().execute()
    if not existing_row or not existing_row.data:
        raise RuntimeError("Profile not found for update")

    row = {
        "full_name": payload.full_name,
        "preferred_language": payload.preferred_language,
        "phone_number": payload.phone_number,
    }
    result = supabase.table("profiles").update(row).eq("id", user_id).execute()
    if not result.data:
        raise RuntimeError("Failed to update profile row")

    # Drop the cached profile so the edit is visible on the next request.
    cache.invalidate_profile(user_id)

    return row_to_profile(result.data[0])
