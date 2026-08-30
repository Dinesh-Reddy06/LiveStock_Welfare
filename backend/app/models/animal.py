"""
Pydantic schemas for `animals`.

Deliberately mirrors only the columns that exist in the current
`animals` table (id, owner_id, location_id, animal_type, name_or_tag,
date_of_birth, approximate_age_years, created_at) — see
docs/animal_herd_management_notes.md for the fields (breed, sex, status)
that were requested but do not exist in the schema yet, and were left out
rather than guessed at or added via an unreviewed migration.
"""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator

ANIMAL_TYPES = ("CATTLE", "BUFFALO", "GOAT", "SHEEP", "POULTRY", "OTHER")


class AnimalCreate(BaseModel):
    animal_type: str
    location_id: str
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
    created_at: Optional[datetime] = None
