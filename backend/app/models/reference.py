from typing import Optional

from pydantic import BaseModel, Field, field_validator


class SymptomOut(BaseModel):
    id: str
    code: str
    category: Optional[str] = None
    severity_weight: int


class LocationOut(BaseModel):
    id: str
    village: str
    block: Optional[str] = None
    district: str
    state: str


# ---------------------------------------------------------------------------
# FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): the shared "an address
# a caller types in themselves" shape, used everywhere a user or record used
# to be given a dropdown of every OTHER user's saved locations (profile
# signup/edit, animal/herd creation, a health report's incident location).
#
# This is deliberately NOT a reference-data lookup exposed to the client —
# it is free-text input from the caller, describing their own address or the
# address relevant to the record they're creating. The backend still stores
# it as a row in the existing `locations` table (reusing the current
# schema/architecture — see app/services/geo_service.get_or_create_location),
# which may resolve to an existing row when the address text genuinely
# matches one already on file (needed so the Community Surveillance engine
# can still detect multiple reports at the same real place) or create a new
# one otherwise. Either way, a caller is only ever POINTED at a row — saving
# a new address never rewrites the content of the row they used to point
# at — so "change my profile address" can never retroactively change a past
# report's location or another record that happens to point at the same row
# (see Requirements Lock V2 section 3 and section 19's privacy rule).
class AddressInput(BaseModel):
    village: str = Field(min_length=1, max_length=200)
    block: Optional[str] = Field(default=None, max_length=200)
    district: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=1, max_length=200)

    @field_validator("village", "district", "state")
    @classmethod
    def _required_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("block")
    @classmethod
    def _optional_blank_to_none(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None
