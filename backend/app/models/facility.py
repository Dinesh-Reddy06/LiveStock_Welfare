"""Pydantic schemas for `facilities` — diagnostic laboratories, veterinary
dispensaries, and hospitals/clinics (MAJOR PHASE 1, section E).

Location-aware, not GPS-aware: a facility is tied to one `locations` row and
relevance/filtering is done by district (the coarsest reliable geographic
signal in this system — see app/services/geo_service.py's own docstring for
why coordinates aren't used). Reference data only; the frontend never
hardcodes a facility list — everything here is read from the database."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.models.reference import LocationOut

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
    """Reference-data maintenance is not a farmer/vet self-service action in
    this milestone — no router exposes this yet (facilities are seeded
    directly, the same way `locations`/`symptoms` reference rows are). Kept
    here so the shape exists once a maintenance UI is actually needed,
    rather than guessing at fields later."""

    name: str = Field(min_length=1, max_length=200)
    facility_type: str
    location_id: str
    phone_number: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("facility_type")
    @classmethod
    def _validate_facility_type(cls, value: str) -> str:
        if value not in FACILITY_TYPES:
            raise ValueError(f"facility_type must be one of {FACILITY_TYPES}")
        return value
