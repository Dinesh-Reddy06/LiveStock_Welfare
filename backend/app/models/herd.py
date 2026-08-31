"""Pydantic schemas for `herds` — mirrors the existing table exactly
(id, owner_id, location_id, animal_type, herd_name, total_count, created_at).

FINAL BUG-FIX pass, req #5: same free-text `address` treatment as
app/models/animal.py — see that module's docstring."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

from app.models.reference import AddressInput, LocationOut

ANIMAL_TYPES = ("CATTLE", "BUFFALO", "GOAT", "SHEEP", "POULTRY", "OTHER")


class HerdCreate(BaseModel):
    animal_type: str
    address: AddressInput
    herd_name: Optional[str] = Field(default=None, max_length=200)
    total_count: int = Field(ge=1)  # matches herds_total_count_check (total_count > 0)

    @field_validator("animal_type")
    @classmethod
    def _validate_animal_type(cls, value: str) -> str:
        if value not in ANIMAL_TYPES:
            raise ValueError(f"animal_type must be one of {ANIMAL_TYPES}")
        return value


class HerdUpdate(HerdCreate):
    pass


class HerdOut(BaseModel):
    id: str
    owner_id: str
    location_id: str
    animal_type: str
    herd_name: Optional[str] = None
    total_count: int
    address: Optional[LocationOut] = None
    created_at: Optional[datetime] = None
