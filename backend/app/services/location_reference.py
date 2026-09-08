"""
Canonical Indian administrative vocabulary: States/UTs, their districts, and
the normalization rules that map whatever a user typed onto them.

Why this exists
---------------
Before this, `locations` was free text all the way down. Two consequences,
both visible in this deployment's live data:

  * There was no district list to pick from — `geo_service.list_districts()`
    derived one from whatever rows already existed, which cannot bootstrap
    and is not India-wide.
  * `get_or_create_location` matched on EXACT text, so "Telangana" and
    "telangana", or "Ranga Reddy" and "rangareddy", produced separate
    `locations` rows. One real village (Gandamguda) had fragmented into four
    rows carrying five profiles, three reports and an alert between them —
    which silently breaks the surveillance engine, since clustering and the
    geospatial rollup both group by exact `location_id`.

So this module does two jobs:

  1. Provides the reference list the address dropdowns are built from
     (State -> District), served through one cached endpoint.
  2. Provides the normalization used on EVERY write, so a village is stored
     once no matter how it was typed.

Matching strategy
-----------------
Three progressively looser passes, first hit wins:

    exact           "Ranga Reddy"    -> "Ranga Reddy"
    casefolded      "ranga reddy"    -> "Ranga Reddy"
    squashed        "rangareddy"     -> "Ranga Reddy"
    alias           "Nellore"        -> "Sri Potti Sriramulu Nellore"

"Squashed" drops every non-alphanumeric character and case, which is what
absorbs the spacing/hyphen/case variants people actually type
("Medchal-Malkajgiri" / "Medchal Malkajgiri", "NTR" / "n.t.r.").

The alias pass covers what squashing cannot: renamed and colloquial
districts, where the two strings genuinely differ ("Nellore" is the everyday
name for "Sri Potti Sriramulu Nellore"; "Allahabad" became "Prayagraj";
"Bangalore Urban" became "Bengaluru Urban"). Aliases are curated per state
in the snapshot and are deliberately unambiguous — a nickname that could
mean two districts is left out rather than guessed.

None of this is fuzzy matching: nothing here guesses at a typo distance,
because silently filing a report under the wrong district is worse than
storing an unrecognised one as-is.

Anything that does not resolve is kept verbatim rather than rejected or
coerced. A village name is free text by nature, and an unrecognised district
(a genuinely new one, or a state this snapshot predates) must not block a
farmer from reporting.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "india_admin.json"

# All-caps tokens up to this length are treated as acronyms and preserved
# ("NTR", "SPSR"); longer ones are normalized out of all-caps.
_ACRONYM_MAX_LENGTH = 4


@lru_cache(maxsize=1)
def _dataset() -> dict:
    """The bundled snapshot, read once per process."""
    with _DATA_FILE.open(encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# Normalization primitives
# ---------------------------------------------------------------------------


def collapse_whitespace(value: Optional[str]) -> str:
    """Trim, and collapse internal runs of whitespace to single spaces.

    This alone fixes the "Ramapuram" / "Ramapuram " / "Ramapuram" duplicates
    that leading, trailing and doubled spaces used to create.
    """
    if not value:
        return ""
    return " ".join(str(value).split())


def _casefold_key(value: str) -> str:
    return collapse_whitespace(value).casefold()


def _squash_key(value: str) -> str:
    """Case-insensitive, punctuation- and space-insensitive comparison key.

    Unicode is normalised first so a decomposed accent compares equal to its
    composed form.
    """
    normalized = unicodedata.normalize("NFKD", collapse_whitespace(value).casefold())
    return re.sub(r"[^a-z0-9]", "", normalized)


def title_case_name(value: Optional[str]) -> str:
    """Display casing for a free-text place name.

    Used for villages, which have no reference list to match against, so
    that "GANDAMGUDA", "gandamguda" and "Gandamguda" all store identically.
    Small connecting words stay lowercase unless they lead, and tokens that
    are already mixed-case or all-caps acronyms are left alone — blindly
    title-casing would turn "NTR" into "Ntr".
    """
    cleaned = collapse_whitespace(value)
    if not cleaned:
        return ""

    minor = {"and", "of", "the", "de", "da"}
    words = cleaned.split(" ")
    out: List[str] = []
    for index, word in enumerate(words):
        # Leave digits and internal capitals ("McLeod") exactly as typed.
        if any(ch.isdigit() for ch in word) or (word[1:] != word[1:].lower() and word != word.upper()):
            out.append(word)
            continue
        # A SHORT all-caps token is an acronym worth preserving ("NTR
        # Nagar"); a long one is just shouting and gets normalized
        # ("GANDAMGUDA" -> "Gandamguda"), which is the case-variant collapse
        # this function exists for.
        if word.isupper() and word.isalpha() and len(word) <= _ACRONYM_MAX_LENGTH:
            out.append(word)
            continue
        lowered = word.lower()
        if index > 0 and lowered in minor:
            out.append(lowered)
            continue
        # Hyphenated and apostrophed parts each get capitalised.
        out.append(re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), lowered))
    return " ".join(out)


# ---------------------------------------------------------------------------
# Reference lookups
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def _state_index() -> Tuple[Dict[str, str], Dict[str, str]]:
    """(casefolded -> canonical, squashed -> canonical) for every state/UT,
    including the snapshot's curated state aliases."""
    by_case: Dict[str, str] = {}
    by_squash: Dict[str, str] = {}
    for state in _dataset()["states"]:
        name = state["name"]
        by_case[_casefold_key(name)] = name
        by_squash[_squash_key(name)] = name
    # Aliases are added after the real names, and never overwrite one.
    for alias, target in _dataset().get("state_aliases", {}).items():
        by_case.setdefault(_casefold_key(alias), target)
        by_squash.setdefault(_squash_key(alias), target)
    return by_case, by_squash


@lru_cache(maxsize=None)
def _district_index(state_name: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    by_case: Dict[str, str] = {}
    by_squash: Dict[str, str] = {}
    for state in _dataset()["states"]:
        if state["name"] != state_name:
            continue
        for district in state["districts"]:
            by_case[_casefold_key(district)] = district
            by_squash[_squash_key(district)] = district
    for alias, target in _dataset().get("district_aliases", {}).get(state_name, {}).items():
        by_case.setdefault(_casefold_key(alias), target)
        by_squash.setdefault(_squash_key(alias), target)
    return by_case, by_squash


def list_states() -> List[dict]:
    """Every State/UT with its districts and map centroid — the payload the
    address dropdowns are built from. One request, cached hard on the client
    (this changes about once a decade)."""
    return [
        {
            "name": state["name"],
            "latitude": state["latitude"],
            "longitude": state["longitude"],
            "districts": list(state["districts"]),
        }
        for state in _dataset()["states"]
    ]


def list_state_names() -> List[str]:
    return [state["name"] for state in _dataset()["states"]]


def districts_for(state: Optional[str]) -> List[str]:
    """Districts of `state`, accepting any spelling this module can resolve.
    Empty list for an unknown state rather than an error."""
    canonical = canonical_state(state)
    if not canonical:
        return []
    for entry in _dataset()["states"]:
        if entry["name"] == canonical:
            return list(entry["districts"])
    return []


def state_centroid(state: Optional[str]) -> Optional[Tuple[float, float]]:
    """Approximate centre of a State/UT, used only to position it on the risk
    map. Never presented as a measured coordinate for anything."""
    canonical = canonical_state(state)
    if not canonical:
        return None
    for entry in _dataset()["states"]:
        if entry["name"] == canonical:
            return entry["latitude"], entry["longitude"]
    return None


def canonical_state(value: Optional[str]) -> Optional[str]:
    """Official State/UT name for whatever was typed, or None if unresolved."""
    cleaned = collapse_whitespace(value)
    if not cleaned:
        return None
    by_case, by_squash = _state_index()
    return by_case.get(_casefold_key(cleaned)) or by_squash.get(_squash_key(cleaned))


def canonical_district(state: Optional[str], value: Optional[str]) -> Optional[str]:
    """Official district name within `state`, or None if unresolved.

    Scoped to the state deliberately: district names repeat across India
    (there is a Hamirpur in both Himachal Pradesh and Uttar Pradesh), so a
    nationwide lookup would resolve to the wrong one.
    """
    cleaned = collapse_whitespace(value)
    canonical_state_name = canonical_state(state)
    if not cleaned or not canonical_state_name:
        return None
    by_case, by_squash = _district_index(canonical_state_name)
    return by_case.get(_casefold_key(cleaned)) or by_squash.get(_squash_key(cleaned))


@lru_cache(maxsize=1)
def _nationwide_district_index() -> Dict[str, List[str]]:
    """squashed district name -> every official name it could mean.

    District names repeat across India, so this deliberately records ALL
    matches rather than the first. Callers use it only when a single match
    exists (see canonical_district_unambiguous).
    """
    index: Dict[str, List[str]] = {}
    for state in _dataset()["states"]:
        for district in state["districts"]:
            index.setdefault(_squash_key(district), []).append(district)
    for state_name, aliases in _dataset().get("district_aliases", {}).items():
        for alias, target in aliases.items():
            index.setdefault(_squash_key(alias), []).append(target)
    return {key: sorted(set(values)) for key, values in index.items()}


def canonical_district_unambiguous(value: Optional[str]) -> Optional[str]:
    """Official district name when the state is not known.

    Used for a professional's declared service area / jurisdiction, which is
    captured as a bare district name. Returns None when the name matches
    districts in more than one state (there is a Hamirpur in both Himachal
    Pradesh and Uttar Pradesh) — guessing there would silently route a vet to
    the wrong end of the country.
    """
    cleaned = collapse_whitespace(value)
    if not cleaned:
        return None
    matches = _nationwide_district_index().get(_squash_key(cleaned), [])
    return matches[0] if len(matches) == 1 else None


# ---------------------------------------------------------------------------
# The write-path normalizer
# ---------------------------------------------------------------------------


# Indian PIN codes are exactly six digits and never start with zero.
_PINCODE_PATTERN = re.compile(r"^[1-9][0-9]{5}$")


def normalize_pincode(value: Optional[str]) -> Optional[str]:
    """A PIN code reduced to its six digits, or None if it is not one.

    Deliberately forgiving about how it was typed ("500 086", "500-086")
    and strict about what it stores: six digits or nothing. A malformed PIN
    is dropped rather than stored, because a wrong PIN in a geocoding query
    is worse than no PIN -- it will confidently resolve somewhere else.
    """
    if value is None:
        return None
    digits = re.sub(r"[^0-9]", "", str(value))
    return digits if _PINCODE_PATTERN.match(digits) else None


def canonicalize_address(
    state: Optional[str],
    district: Optional[str],
    village: Optional[str],
    block: Optional[str] = None,
    locality: Optional[str] = None,
    pincode: Optional[str] = None,
) -> Dict[str, Optional[str]]:
    """Normalize one address into the form that gets STORED.

    State and district resolve against the reference list where possible and
    otherwise keep their typed text, tidied. Village, locality and block have
    no reference list, so they are whitespace-collapsed and title-cased --
    enough to collapse the case and spacing variants that were fragmenting
    real villages, without pretending to validate names nobody has a
    canonical list for.

    LOCALITY exists because a village name alone is frequently ambiguous.
    There is more than one Gandamguda in Ranga Reddy district; "Gandamguda,
    Ranga Reddy" cannot pick between them, and a geocoder handed that string
    will quietly choose one. The locality (and the PIN code) are what make
    the address specific enough to resolve to the place the user meant.
    """
    canonical_state_name = canonical_state(state) or title_case_name(state)
    canonical_district_name = (
        canonical_district(canonical_state_name, district) or title_case_name(district)
    )
    return {
        "state": canonical_state_name or "",
        "district": canonical_district_name or "",
        "village": title_case_name(village),
        "block": title_case_name(block) or None,
        "locality": title_case_name(locality) or None,
        "pincode": normalize_pincode(pincode),
    }


# The parts of an address that decide whether two rows are the same place,
# in the order they are joined into the dedupe key. Order is arbitrary but
# must stay stable: changing it changes every key.
_DEDUPE_PARTS = ("state", "district", "block", "village", "locality", "pincode")


def dedupe_key(
    state: Optional[str],
    district: Optional[str],
    village: Optional[str],
    block: Optional[str] = None,
    locality: Optional[str] = None,
    pincode: Optional[str] = None,
) -> str:
    """The identity of a real place, for "have we already got this one?".

    CANONICALIZES FIRST, then squashes. Both steps are needed and they catch
    different things: squashing alone makes "ranga reddy" and "rangareddy"
    match, but only canonicalization makes "Nellore" and "Sri Potti
    Sriramulu Nellore" match, because those two strings share no substring.

    LOCALITY AND PIN CODE ARE PART OF THE IDENTITY. Two Gandamgudas in the
    same district that differ by locality or PIN are two different places
    and must stay two rows -- merging them would put one village's reports
    on another village's map marker. The flip side is equally deliberate: a
    row created before these fields existed has neither, so it keeps its old
    key and continues to match addresses typed without them, and no existing
    location is orphaned by this change.

    This is the Python-side twin of the database's normalized unique index.
    The index is built on the same squash rule applied to the STORED values,
    which are already canonical because canonicalize_address runs on every
    write -- so the two agree as long as writes go through that path.
    """
    canonical = canonicalize_address(state, district, village, block, locality, pincode)
    return "|".join(_squash_key(canonical[part] or "") for part in _DEDUPE_PARTS)
