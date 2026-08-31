"""Pydantic schemas for `facilities` — the Diagnostic Center/Lab directory
(also veterinary dispensaries and hospitals/clinics).

Location-aware, not GPS-aware: a facility is tied to one `locations` row and
relevance/filtering is done by district (the coarsest reliable geographic
signal in this system — see app/services/geo_service.py's own docstring for
why coordinates aren't used).

FINAL BUG-FIX pass, req #10: this is now a lightweight, self-service
registration directory rather than fixed preloaded reference data — any
authenticated professional (veterinarian, para-vet, official) can register a
new center via POST /facilities (see app/services/facility_service.py),
giving its own address (never picked from a dropdown of other users'
addresses — see AddressInput). A vet's diagnostics view only ever shows
centers actually registered in their applicable district; there is no
"seed every district with fake facilities" step, and an empty result is
shown as a plain empty state, never invented."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.models.reference import AddressInput, LocationOut

FACILITY_TYPES = ("LABORATORY", "DISPENSARY", "HOSPITAL", "CLINIC")


class FacilityOut(BaseModel):
    id: str
    name: str
    facility_type: str
    location: LocationOut
    phone_number: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None


class FacilityCreate(BaseModel):
    """POST /facilities — register a new diagnostic center/lab (or
    dispensary/hospital/clinic). Deliberately minimal: this is a directory
    entry, not a full facility-management workflow."""

    name: str = Field(min_length=1, max_length=200)
    facility_type: str
    address: AddressInput
    phone_number: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("facility_type")
    @classmethod
    def _validate_facility_type(cls, value: str) -> str:
        if value not in FACILITY_TYPES:
            raise ValueError(f"facility_type must be one of {FACILITY_TYPES}")
        return value
