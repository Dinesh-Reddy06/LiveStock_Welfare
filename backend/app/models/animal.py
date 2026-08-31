"""
Pydantic schemas for `animals`.

Mirrors the columns that exist in the current `animals` table (id, owner_id,
location_id, animal_type, name_or_tag, date_of_birth, approximate_age_years,
created_at) — see docs/animal_herd_management_notes.md for the fields
(breed, sex, status) that were requested but do not exist in the schema yet.

FINAL BUG-FIX pass, req #5: animal creation/editing takes a free-text
`address` (village/block/district/state), prefilled from the farmer's own
saved profile address on the frontend but fully editable — never a dropdown
built from other farmers' animals/locations. Each animal's `location_id`
points at its own dedicated `locations` row (app/services/animal_service.py),
so editing one animal's address never touches another animal's, a report's,
or the farmer's own profile address.
"""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.models.reference import AddressInput, LocationOut

ANIMAL_TYPES = ("CATTLE", "BUFFALO", "GOAT", "SHEEP", "POULTRY", "OTHER")


class AnimalCreate(BaseModel):
    animal_type: str
    address: AddressInput
    name_or_tag: Optional[str] = Field(default=None, max_length=200)
    date_of_birth: Optional[date] = None
    approximate_age_years: Optional[int] = Field(default=None, ge=0)

    @field_validator("animal_type")
    @classmethod
    def _validate_animal_type(cls, value: str) -> str:
        if value not in ANIMAL_TYPES:
            raise ValueError(f"animal_type must be one of {ANIMAL_TYPES}")
        return value


# Full-replace update (same required shape as create) rather than a partial
# PATCH — simpler to reason about for this milestone; every field the form
# shows is sent back on every save.
class AnimalUpdate(AnimalCreate):
    pass


class AnimalOut(BaseModel):
    id: str
    owner_id: str
    location_id: str
    animal_type: str
    name_or_tag: Optional[str] = None
    date_of_birth: Optional[date] = None
    approximate_age_years: Optional[int] = None
    # Populated server-side by joining location_id -> locations (see
    # animal_service._to_animal_out) so the edit form can prefill the
    # editable address fields without a second, other-users-exposing fetch.
    address: Optional[LocationOut] = None
    created_at: Optional[datetime] = None
