import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

VALID_ROLES = ("FARMER", "VETERINARIAN", "FIELD_WORKER", "OFFICIAL")

# Deliberately loose: this only guards against obviously-invalid input (e.g.
# random text), not a specific national numbering plan. Farmers may enter a
# local 10-digit number, or one with a country code / spaces / dashes.
_PHONE_PATTERN = re.compile(r"^[0-9+\-\s()]{6,20}$")


def _validate_phone_number(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _PHONE_PATTERN.match(cleaned):
        raise ValueError("Enter a valid phone number (digits, spaces, +, -, ( ) only).")
    return cleaned


class ProfileCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    role: str = Field(default="FARMER")
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    location_id: Optional[str] = None
    # Optional contact number (README follow-up: added so reports can be
    # followed up on without asking for a phone number on every submission).
    # Treated as private contact info — see profiles router/service for the
    # access rules.
    phone_number: Optional[str] = None

    @field_validator("role")
    @classmethod
    def _validate_role(cls, value: str) -> str:
        if value not in VALID_ROLES:
            raise ValueError(f"role must be one of {VALID_ROLES}")
        return value

    @field_validator("phone_number")
    @classmethod
    def _validate_phone_number(cls, value: Optional[str]) -> Optional[str]:
        return _validate_phone_number(value)


class ProfileUpdate(BaseModel):
    """Payload for PUT /profiles/me. Deliberately excludes `role` — role
    changes are not self-service in this milestone."""

    full_name: str = Field(min_length=1, max_length=200)
    preferred_language: str = Field(default="en", min_length=2, max_length=10)
    location_id: Optional[str] = None
    phone_number: Optional[str] = None

    @field_validator("phone_number")
    @classmethod
    def _validate_phone_number(cls, value: Optional[str]) -> Optional[str]:
        return _validate_phone_number(value)


class Profile(BaseModel):
    id: str
    full_name: str
    role: str
    preferred_language: str
    location_id: Optional[str] = None
    phone_number: Optional[str] = None
    created_at: Optional[datetime] = None
