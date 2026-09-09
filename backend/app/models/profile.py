import re
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.reference import AddressInput, LocationOut, validate_village_id

VALID_ROLES = ("FARMER", "VETERINARIAN", "OFFICIAL", "PARA_VET")
_GEO_ROLES = ("VETERINARIAN", "PARA_VET")
MAX_SERVICE_AREAS = 5

# PHASE 2 (2026), item 1: Vet/Para-Vet/Official require professional
# verification before they get normal dashboard access; Farmer does not.
# Kept as its own tuple (rather than reusing _GEO_ROLES + "OFFICIAL") so
# "who needs verification" has one obvious answer, independent of the
# unrelated "who registers a district+service-area" question.
PROFESSIONAL_ROLES = ("VETERINARIAN", "PARA_VET", "OFFICIAL")

# ADMIN is deliberately NOT in VALID_ROLES above -- VALID_ROLES is what
# ProfileCreate (the public signup payload) accepts, and ADMIN must never be
# self-selectable at signup (item 6). It's a real, separate role at the
# database level (see the profiles_role_check constraint) and on the
# Profile *output* model below -- just never on the signup input side.
ADMIN_ROLE = "ADMIN"

VERIFICATION_STATUSES = ("ACTIVE", "PENDING", "APPROVED", "REJECTED")

# Deliberately loose: this only guards against obviously-invalid input (e.g.
# random text), not a specific national numbering plan. Farmers may enter a
# local 10-digit number, or one with a country code / spaces / dashes.
_PHONE_PATTERN = re.compile(r"^[0-9+\-\s()]{6,20}$")


def _validate_phone_number(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Phone number is required.")
    if not _PHONE_PATTERN.match(cleaned):
        raise ValueError("Enter a valid phone number (digits, spaces, +, -, ( ) only).")
    return cleaned


class ServiceVillageInput(BaseModel):
    """One village a Veterinarian/Para-Vet declares they will cover.

    WHY THIS IS NOT JUST A STRING
    -----------------------------
    Service areas used to be plain names, and eligibility was decided by
    comparing that text to the village text on a case. India has many
    villages that share a name -- there is more than one Gandamguda in Ranga
    Reddy district alone -- so "same string" and "same place" are simply
    different questions, and no amount of normalisation closes that gap.

    `village_id` is the gazetteer identity (see village_service), and it is
    what case assignment matches on. `name` is kept alongside it for display
    and for the one case the id cannot cover: a hamlet OpenStreetMap has
    never heard of, typed by hand. Such a row has `village_id = None` and
    falls back to the old name comparison -- which is correct, because
    without an id there is nothing better to compare.
    """

    name: str = Field(min_length=1, max_length=200)
    village_id: Optional[str] = Field(default=None, max_length=100)

    @field_validator("village_id")
    @classmethod
    def _validate_village_id(cls, value: Optional[str]) -> Optional[str]:
        # Same shape check as AddressInput: a malformed id must become a 422
        # here, not a Postgres type error partway through creating a profile.
        return validate_village_id(value)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A service-area village name is required.")
        return cleaned


class ProfileCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    role: str = Field(default="FARMER")
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    # FINAL BUG-FIX pass, req #1: phone is now mandatory for every role, and
    # signup asks for the caller's OWN address (never a dropdown of other
    # users' addresses) -- see AddressInput's own docstring. `address` is
    # stored as a fresh, exclusively-owned `locations` row (profile_service
    # .create_profile), never matched/reused against anyone else's address.
    phone_number: str
    address: AddressInput

    # ---------------------------------------------------------------------
    # PHASE 1 (2026): role-specific registration fields, collected ONCE here
    # and never editable afterward (see ProfileUpdate below, and the
    # "prototype location rule" -- items 3/7/9/10 of the Phase 1 brief).
    # ---------------------------------------------------------------------

    # VETERINARIAN / PARA_VET (req #7/#9): the one district they primarily
    # serve, plus 1-5 service-area villages, both required for these two
    # roles and rejected for everyone else (see _check_role_specific_fields).
    primary_district: Optional[str] = Field(default=None, max_length=200)
    service_areas: List[str] = Field(default_factory=list)
    # The same service areas, carrying their gazetteer ids. This is the
    # field the current frontend sends; `service_areas` above stays for
    # older clients and for anything that only has names to offer. When both
    # arrive, this one wins and `service_areas` is derived from it, so there
    # is exactly one list downstream and the two can never disagree.
    service_area_villages: List[ServiceVillageInput] = Field(default_factory=list)

    # OFFICIAL (req #10): department/organisation and designation, plus the
    # same `primary_district` field above reused as their single jurisdiction
    # district (max ONE district for this prototype) -- jurisdiction STATE
    # is simply `address.state`, never a second, redundant state field.
    department: Optional[str] = Field(default=None, max_length=200)
    designation: Optional[str] = Field(default=None, max_length=200)

    # PHASE 2 (2026), item 2: a generic professional identifier -- the vet's
    # veterinary-council registration/license number, the para-vet's
    # employee/registration number, or the official's employee ID. Required
    # for the three PROFESSIONAL_ROLES, rejected for FARMER (same pattern as
    # every other role-specific field on this model). Supporting *documents*
    # (identity proof, license/registration proof, appointment proof) are
    # uploaded separately after the profile row exists -- see
    # POST /profiles/me/documents -- since ProfileCreate is a JSON payload,
    # not a multipart one.
    professional_id_number: Optional[str] = Field(default=None, max_length=200)

    @field_validator("role")
    @classmethod
    def _validate_role(cls, value: str) -> str:
        if value not in VALID_ROLES:
            raise ValueError(f"role must be one of {VALID_ROLES}")
        return value

    @field_validator("phone_number")
    @classmethod
    def _validate_phone_number(cls, value: str) -> str:
        return _validate_phone_number(value)

    @model_validator(mode="after")
    def _check_role_specific_fields(self) -> "ProfileCreate":
        if self.role in _GEO_ROLES:
            if not (self.primary_district or "").strip():
                raise ValueError(f"primary_district is required for role {self.role}.")
            # One list downstream, whichever field it arrived in. The
            # structured form is authoritative when present; the flat names
            # are promoted to id-less entries otherwise, which is exactly
            # what an older client can express.
            if self.service_area_villages:
                self.service_areas = [v.name for v in self.service_area_villages]
            else:
                self.service_area_villages = [
                    ServiceVillageInput(name=a.strip()) for a in self.service_areas if a and a.strip()
                ]
                self.service_areas = [v.name for v in self.service_area_villages]
            areas = self.service_areas
            if not (1 <= len(areas) <= MAX_SERVICE_AREAS):
                raise ValueError(
                    f"Provide between 1 and {MAX_SERVICE_AREAS} service-area villages for role {self.role}."
                )
            if self.department or self.designation:
                raise ValueError(f"department/designation do not apply to role {self.role}.")
        elif self.role == "OFFICIAL":
            if not (self.primary_district or "").strip():
                raise ValueError("primary_district (jurisdiction district) is required for role OFFICIAL.")
            if not (self.department or "").strip():
                raise ValueError("department is required for role OFFICIAL.")
            if not (self.designation or "").strip():
                raise ValueError("designation is required for role OFFICIAL.")
            if self.service_areas or self.service_area_villages:
                raise ValueError("service_areas do not apply to role OFFICIAL (jurisdiction is district-only).")
        else:
            # FARMER: none of these role-specific fields apply. Rejected
            # rather than silently ignored so a frontend bug (sending them
            # for the wrong role) surfaces immediately instead of storing
            # data nobody will ever see.
            if (
                self.primary_district
                or self.service_areas
                or self.service_area_villages
                or self.department
                or self.designation
            ):
                raise ValueError("primary_district/service_areas/department/designation only apply to non-FARMER roles.")

        if self.role in PROFESSIONAL_ROLES:
            if not (self.professional_id_number or "").strip():
                raise ValueError(f"professional_id_number is required for role {self.role}.")
        elif self.professional_id_number:
            raise ValueError("professional_id_number only applies to VETERINARIAN/PARA_VET/OFFICIAL.")
        return self


class ProfileUpdate(BaseModel):
    """Payload for PUT /profiles/me.

    PHASE 1 (item 3, "prototype location rule"): deliberately excludes
    `address` as of this pass -- a registered address, and (for
    Vet/Para-Vet/Official) service areas/jurisdiction, are captured once at
    signup and are DISPLAY-ONLY afterward; there is no self-service editing
    of any of them any more. Also still excludes `role`, unchanged from
    before -- role changes are not self-service in this milestone. Only
    name, language and phone stay editable.
    """

    full_name: str = Field(min_length=1, max_length=200)
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    phone_number: str

    @field_validator("phone_number")
    @classmethod
    def _validate_phone_number(cls, value: str) -> str:
        return _validate_phone_number(value)


class Profile(BaseModel):
    id: str
    full_name: str
    role: str
    preferred_language: str
    # Internal FK, kept for callers that still need the raw id (e.g. the
    # weather endpoints) -- never accepted back from the client (see
    # ProfileCreate above, which takes `address` instead; ProfileUpdate no
    # longer accepts an address at all -- see its docstring).
    location_id: Optional[str] = None
    # The caller's own address, set once at registration and shown here for
    # display only from then on (PHASE 1, item 3) -- populated server-side
    # by joining `location_id` -> `locations`; never a picklist of every
    # address on file (Requirements Lock V2 section 19).
    address: Optional[LocationOut] = None
    phone_number: Optional[str] = None
    # PHASE 1: registered-once, display-only coverage fields -- see
    # ProfileCreate above. `None`/empty for FARMER, and for a
    # Vet/Para-Vet/Official account that predates this phase (the existing
    # "unscoped, sees everything" compatibility fallback still applies to
    # those -- see geo_service.location_priority).
    primary_district: Optional[str] = None
    service_areas: List[str] = Field(default_factory=list)
    department: Optional[str] = None
    designation: Optional[str] = None
    professional_id_number: Optional[str] = None

    # WHERE THIS PERSON IS, as they pinned it themselves: a farmer's farm, a
    # vet or para-vet's clinic/base. Distinct from `service_areas`, which is
    # where a professional is willing to travel to, and distinct from
    # `address`, whose `locations` row is SHARED by everyone in the village
    # and therefore can never hold one person's pin.
    #
    # Read back so a report can default its incident pin to the farmer's own
    # farm, and so ranking can measure a professional's travel distance.
    # Null for every account that has not pinned -- which stays null rather
    # than being filled in with a village or district centroid, because
    # "roughly the village" is not the same claim as "this is my farm".
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coordinate_precision: Optional[str] = None

    # PHASE 2 (2026), items 4/5: FARMER and ADMIN are always "ACTIVE"
    # (immediate access, no verification step). VETERINARIAN/PARA_VET/
    # OFFICIAL start "PENDING" at signup and move to "APPROVED" or
    # "REJECTED" only via an ADMIN action (see verification_service.py) --
    # never self-service, never client-settable.
    verification_status: str = "ACTIVE"
    rejection_reason: Optional[str] = None
    # Denormalized from auth.users at signup, display/admin use only (e.g.
    # the admin verification dashboard needs an applicant's email) -- never
    # used for authentication, which stays entirely Supabase Auth's job.
    email: Optional[str] = None
    created_at: Optional[datetime] = None
