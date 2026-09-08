from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


class SymptomOut(BaseModel):
    id: str
    code: str
    category: Optional[str] = None
    severity_weight: int


class LocationOut(BaseModel):
    id: str
    village: str
    # Locality/area within the village or city. Optional, but it is what
    # makes an ambiguous village name specific -- there is more than one
    # Gandamguda in Ranga Reddy district.
    locality: Optional[str] = None
    # Mandal / block / tehsil, where the state uses one.
    block: Optional[str] = None
    district: str
    state: str
    # Six-digit Indian PIN code. The single most useful field for resolving
    # an address to the right point on the map.
    pincode: Optional[str] = None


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
# STRUCTURED, and one shape everywhere. Registration, profile, an animal's
# or herd's address, and a health report's incident location all use this
# same model -- there is deliberately no second address format for "the case
# happened somewhere else". A farmer reporting from a different place fills
# in the same fields, which is what lets one geocoding strategy, one dedupe
# rule and one map serve all of them.
#
# Village + district alone was not specific enough to place a farm. There is
# more than one Gandamguda in Ranga Reddy, and a geocoder handed the shorter
# string picks one without telling you. `locality` and `pincode` are what
# make the address resolve to the place the user actually meant; both are
# optional, because plenty of real rural addresses have neither, and the
# geocoding ladder degrades honestly when they are absent.
class AddressInput(BaseModel):
    village: str = Field(min_length=1, max_length=200)
    locality: Optional[str] = Field(default=None, max_length=200)
    block: Optional[str] = Field(default=None, max_length=200)
    district: str = Field(min_length=1, max_length=200)
    state: str = Field(min_length=1, max_length=200)
    pincode: Optional[str] = Field(default=None, max_length=20)

    @field_validator("village", "district", "state")
    @classmethod
    def _required_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("locality", "block")
    @classmethod
    def _optional_blank_to_none(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("pincode")
    @classmethod
    def _valid_pincode_or_none(cls, value: Optional[str]) -> Optional[str]:
        """Six digits, or rejected outright.

        Not silently dropped: a user who typed a PIN and got no error would
        reasonably assume it was used. An Indian PIN code is six digits and
        never starts with zero.
        """
        if value is None:
            return None
        digits = "".join(ch for ch in str(value) if ch.isdigit())
        if not digits:
            return None
        if len(digits) != 6 or digits[0] == "0":
            raise ValueError("Enter a valid 6-digit PIN code.")
        return digits


class AdminAreaOut(BaseModel):
    """One State/UT and its districts, for the address dropdowns and for
    positioning the state on the geospatial risk map.

    `latitude`/`longitude` are an APPROXIMATE geographic centre of the state,
    used only to place a marker. They are never presented as a measured
    coordinate of anything, and never written to `locations`.
    """

    name: str
    latitude: float
    longitude: float
    districts: List[str] = Field(default_factory=list)
