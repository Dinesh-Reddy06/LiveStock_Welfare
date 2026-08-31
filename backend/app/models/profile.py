import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.models.reference import AddressInput, LocationOut

VALID_ROLES = ("FARMER", "VETERINARIAN", "OFFICIAL", "PARA_VET")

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


class ProfileUpdate(BaseModel):
    """Payload for PUT /profiles/me. Deliberately excludes `role` — role
    changes are not self-service in this milestone."""

    full_name: str = Field(min_length=1, max_length=200)
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    phone_number: str
    address: AddressInput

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
    # ProfileCreate/ProfileUpdate above, which take `address` instead).
    location_id: Optional[str] = None
    # The caller's own editable address, prefilled on the profile form.
    # Populated server-side by joining `location_id` -> `locations`; never a
    # picklist of every address on file (Requirements Lock V2 section 19).
    address: Optional[LocationOut] = None
    phone_number: Optional[str] = None
    created_at: Optional[datetime] = None
