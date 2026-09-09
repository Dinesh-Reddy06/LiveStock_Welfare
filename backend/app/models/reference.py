import uuid
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


def validate_village_id(value: Optional[str]) -> Optional[str]:
    """Gazetteer ids are UUIDs, and the columns that store them are typed
    `uuid`. Checking the shape here turns a malformed id into a clear 422
    instead of a 500 from Postgres halfway through creating a profile.

    A blank string becomes None -- an HTML form that submits an empty field
    is saying "no village chosen", not "a village whose id is the empty
    string".
    """
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        uuid.UUID(cleaned)
    except (ValueError, AttributeError, TypeError):
        raise ValueError("village_id must be a gazetteer id from GET /reference/villages.")
    return cleaned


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
    # Link to the canonical OpenStreetMap village, when this place could be
    # matched to one. THIS is what case assignment compares — not the text
    # above it. None for an address whose village is not in the gazetteer,
    # or for a row created before the gazetteer existed; those fall back to
    # name matching (see geo_service._serves_village).
    village_id: Optional[str] = None
    # The PLACE's coordinate, resolved by geocoding and shared by everyone
    # registered here — a village or district centre, never anybody's farm.
    # `coordinate_precision` says which: EXACT / DISTRICT / STATE. A personal
    # pin is USER_PINNED and lives on the profile or report that collected
    # it, never on this row, because two farmers in one village share it.
    #
    # Exposed so a case can fall back to the village's own position when no
    # one pinned the incident, and so the map can draw a coarse coordinate
    # differently from a precise one instead of implying accuracy it
    # doesn't have.
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    coordinate_precision: Optional[str] = None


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

    # ---------------------------------------------------------------------
    # STRUCTURED GEOGRAPHY. Both optional, and they answer different
    # questions — conflating them is what the old text matching did wrong.
    # ---------------------------------------------------------------------

    # WHICH PLACE this is, as a gazetteer id. This is what case assignment
    # compares; it is a property of the village, shared by everyone in it.
    village_id: Optional[str] = Field(default=None)

    # WHERE EXACTLY, as the user's own dropped pin. This is personal to the
    # record being created — one farmer's farm, or one incident's site — and
    # is deliberately NOT written to the shared `locations` row, because two
    # farmers in one village share that row and would overwrite each other.
    # It lands on `profiles` or `health_reports` instead.
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _coordinates_come_as_a_pair(self) -> "AddressInput":
        """Half a coordinate is not a position. Rejecting the pair outright
        beats storing a latitude with no longitude, which would satisfy the
        database's own pairing constraint only by being silently dropped."""
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both latitude and longitude, or neither.")
        return self

    @field_validator("village_id")
    @classmethod
    def _validate_village_id(cls, value: Optional[str]) -> Optional[str]:
        return validate_village_id(value)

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


class VillageOut(BaseModel):
    """One settlement from the OpenStreetMap-sourced gazetteer.

    `id` is the stable village id used for ASSIGNMENT — a case's village and
    a professional's service area are compared as these ids, never as typed
    text.

    `id` is None for a suggestion that came from village names already on
    file rather than from the gazetteer (the fallback used when Overpass is
    unreachable). Choosing one of those is treated exactly like typing the
    name by hand: the address still saves, it simply has no gazetteer link
    until that district can be fetched. Callers must therefore handle a null
    id rather than assume every option carries one.

    `latitude`/`longitude` are the settlement's own published coordinate,
    used to centre the location picker. They are NOT the user's farm — that
    is whatever the user pins, stored per-profile.
    """

    id: Optional[str] = None
    name: str
    state: str
    district: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    place_type: Optional[str] = None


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
