"""
Dev-only demo data generator for Community Disease Surveillance & Early
Warning.

WHY THIS EXISTS
----------------
The early-warning engine (app/services/surveillance_engine.py) looks for
patterns *across* real health_reports — a symptom shared by several reports
in one village, an unusual spike in report volume, elevated deaths. A brand
new local database usually has only a handful of real reports, which is not
enough for any of that to show up. This script exists purely so a developer
(or a demo) can see the Official dashboard actually populated with alerts,
without inventing a separate/fake data source for the dashboard to read —
per the project brief, the dashboard must only ever show real
`health_reports` data.

HOW IT WORKS
------------
This is a plain script, not an API endpoint — adding a privileged HTTP
surface just for demo data isn't worth the security exposure. It:

  1. Reuses an EXISTING farmer profile as the reporter (never invents a
     fake user/profile) — it queries for one and stops with a clear error
     if none exists.
  2. Creates a small number of clearly-named demo locations (village names
     start with "Demo Village") so they're easy to spot and remove later,
     and never collide with real village data.
  3. Submits synthetic health reports through the REAL
     `health_report_service.submit_health_report()` path — the same triage
     evaluation, validation and insert logic a real farmer's submission
     goes through — then backdates each report's created_at/updated_at so
     the reports land inside the engine's detection windows (recent
     cluster, mortality, and volume-spike scenarios). Every description is
     prefixed "[DEMO DATA]" for easy identification and cleanup.
  4. Runs the real detection engine once at the end so the Official
     dashboard has real alerts waiting, generated from this now-real (if
     synthetic) report data — nothing about the dashboard's read path is
     special-cased for demo data.

This does NOT touch or replace the real reporting workflow in any way: a
farmer filing a real report, a vet claiming a case, etc. are completely
unaffected. Demo rows are ordinary rows in the same tables, just
recognizable by their location names / description prefix.

BROADER SCENARIO (seed_broader_scenario, runs after seed() by default)
------------------------------------------------------------------------
seed() above only ever produces the three alert-triggering scenarios. A
demo/dashboard also needs to show the *ordinary* case volume, other roles'
workflows, and the health-records tables that seed() never touches.
seed_broader_scenario() adds, all through real service-layer functions
(never a hand-computed shortcut):

  - A second district ("Demo District Two", 2 villages) with 6 "everyday"
    reports across the MEDIUM/HIGH/URGENT triage range, spaced far enough
    apart that they do NOT themselves trigger any surveillance alert (see
    the function's own docstring for why LOW never occurs).
  - One animal and one herd (owned by the same real farmer reused above),
    each linked from one of the reports.
  - Vaccination and treatment records for that animal/herd.
  - Two reference facilities (a dispensary and a laboratory).
  - One report taken through the FULL case lifecycle end to end: farmer
    requests assistance -> vet claims it -> vet requests a diagnostic
    referral and later records its result -> a para-vet adds a field visit
    note -> the vet escalates it to officials. Every step goes through the
    same service function (and generates the same in-app notifications)
    the real API endpoints use.
  - Additive-only extensions to the real veterinarian's/official's
    district coverage so the new district is actually routed to someone
    (never replaces their existing coverage — see _extend_district_coverage).

This step requires a real VETERINARIAN, OFFICIAL, and PARA_VET profile to
already exist (same "never invent a fake user" rule as the farmer above);
pass --skip-broader to run only the original three scenarios if your
database doesn't have those yet.

SYNTHETIC-IDENTITY SCENARIO (seed_synthetic_identities_scenario, runs after seed_broader_scenario by
default)
------------------------------------------------------------------------------------------------------
Unlike every other function above, this one DOES create brand-new accounts rather than reusing existing
ones -- because demonstrating district-scoped notification routing needs a vet/official who provably
does NOT cover a given district, which isn't possible with only the developer's own real accounts. It
adds 8 new, genuinely-loginable but unmistakably-synthetic accounts (full_name prefixed "[DEMO] <Role>
--", email on the reserved, non-deliverable @sih2026-demo.test domain, fake phone numbers, password
"Demo@12345") across three districts, and a new "Demo District Three" covered ONLY by two of them (a
new vet and a new official) -- never the real veterinarian/official -- so a 3-report demo there,
carried through a real request -> claim -> resolve lifecycle, is a genuine, checkable demonstration that
the real vet/official are correctly excluded from that district's routing. Every step is idempotent
(identities are reused by full_name, the report/lifecycle batch is skipped entirely if already present)
and never touches any existing account or data.

USAGE
-----
Run from the `backend/` directory (so `.env` resolves the same way it does
for the FastAPI app) with the `--yes` flag as a deliberate confirmation:

    cd backend
    python -m scripts.seed_demo_surveillance_data --yes
    python -m scripts.seed_demo_surveillance_data --yes --skip-broader  # original 3 scenarios only
    python -m scripts.seed_demo_surveillance_data --yes --skip-synthetic-identities  # no new accounts

Locations/animals/herds/facilities are looked up by name before creating
new ones, so re-running is safe there; health_reports (and the
vaccination/treatment/referral/escalation rows tied to them) are NOT
deduplicated — same behavior seed() already had — so re-running adds
another batch rather than endlessly multiplying reference data.

CLEANUP
-------
Demo rows are ordinary rows, so removal is ordinary SQL, e.g.:

    delete from health_reports where description like '[DEMO DATA]%';
    delete from locations where village like 'Demo Village%';
    delete from animals where name_or_tag = 'Demo Cow A';
    delete from herds where herd_name = 'Demo Herd Central';
    delete from facilities where name like 'Demo District%';
    -- (alerts/alert_reports/diagnostic_referrals/case_escalations/
    --  case_updates/notifications referencing only-demo reports can then
    --  be cleared with the Official dashboard's alert status controls, or
    --  by re-running POST /official/alerts/recompute afterwards.)
"""
import argparse
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/

from app.core.supabase_client import get_supabase_admin  # noqa: E402
from app.models.care import TreatmentCreate, VaccinationCreate  # noqa: E402
from app.models.diagnostics import DiagnosticReferralCreate, DiagnosticReferralStatusUpdate  # noqa: E402
from app.models.escalation import CaseEscalationCreate  # noqa: E402
from app.models.health_report import CaseStatusUpdate, HealthReportCreate  # noqa: E402
from app.services import (  # noqa: E402
    care_service,
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    surveillance_engine,
    vet_case_service,
)

DEMO_DESCRIPTION_PREFIX = "[DEMO DATA]"

# Three villages, one per detector, so each early-warning scenario is
# unambiguous to point at on the dashboard.
DEMO_LOCATIONS = [
    {"village": "Demo Village North", "block": "Demo Block", "district": "Demo District", "state": "Demo State"},
    {"village": "Demo Village East", "block": "Demo Block", "district": "Demo District", "state": "Demo State"},
    {"village": "Demo Village South", "block": "Demo Block", "district": "Demo District", "state": "Demo State"},
]

# A second, separate district used only by seed_broader_scenario() below --
# kept apart from DEMO_LOCATIONS so the three original surveillance
# scenarios above are never touched by the broader/"everyday case volume"
# data this adds.
DEMO_DISTRICT_TWO_LOCATIONS = [
    {"village": "Demo Village West", "block": "Demo Block Two", "district": "Demo District Two", "state": "Demo State Two"},
    {"village": "Demo Village Central", "block": "Demo Block Two", "district": "Demo District Two", "state": "Demo State Two"},
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_or_create_locations(supabase, locations: list = DEMO_LOCATIONS) -> dict:
    """Returns {village_name: location_id}, reusing existing demo locations
    by name so re-running this script doesn't pile up duplicates."""
    ids = {}
    for loc in locations:
        existing = (
            supabase.table("locations").select("id").eq("village", loc["village"]).limit(1).execute()
        )
        if existing.data:
            ids[loc["village"]] = existing.data[0]["id"]
            continue
        inserted = supabase.table("locations").insert(loc).execute()
        ids[loc["village"]] = inserted.data[0]["id"]
    return ids


def _address_by_village(locations: list) -> dict:
    """Maps village name -> its address dict (village/block/district/state).

    FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS (2026): `HealthReportCreate`
    no longer accepts a `location_id` -- it takes the caller's own free-text
    `address` and resolves it server-side via `geo_service.get_or_create_
    location` (see app/models/health_report.py, app/models/reference.py).
    This helper hands `_submit_backdated_report` the same address dict used
    to pre-create the row via `_get_or_create_locations` above, so the
    server-side exact-text-match lookup lands on that very row instead of
    minting a duplicate."""
    return {loc["village"]: loc for loc in locations}


def _get_demo_reporter_id(supabase) -> str:
    """Reuses an existing FARMER profile — this script never invents a
    fake user, per the project's real-data-only requirement."""
    result = supabase.table("profiles").select("id").eq("role", "FARMER").limit(1).execute()
    if not result.data:
        raise SystemExit(
            "No FARMER profile exists yet in this database. Sign up at least one "
            "farmer account through the app first, then re-run this script."
        )
    return result.data[0]["id"]


def _get_profile_id(supabase, role: str) -> str:
    """Reuses an existing profile of the given role -- same "never invent a
    fake user" rule as _get_demo_reporter_id, generalized to any role. Used
    by seed_broader_scenario() to find a real VETERINARIAN/OFFICIAL/PARA_VET
    account to act as the demo's vet/official/para-vet."""
    result = supabase.table("profiles").select("id").eq("role", role).limit(1).execute()
    if not result.data:
        raise SystemExit(
            f"No {role} profile exists yet in this database. Sign up at least one "
            f"{role.title()} account through the app first, then re-run this script."
        )
    return result.data[0]["id"]


def _get_symptom_ids(supabase, codes: list) -> dict:
    result = supabase.table("symptoms").select("id,code").in_("code", codes).execute()
    found = {row["code"]: row["id"] for row in (result.data or [])}
    missing = [c for c in codes if c not in found]
    if missing:
        raise SystemExit(
            f"Expected symptom code(s) {missing} not found in the `symptoms` table. "
            "This script assumes the standard reference data from Phase 0 is seeded."
        )
    return found


def _submit_backdated_report(supabase, reporter_id: str, *, address: dict, days_ago: float,
                              animal_type: str, affected_count: int, death_count: int,
                              symptom_ids: list, condition_trend: str, scenario: str,
                              animal_id: str = None, herd_id: str = None,
                              description: str = None) -> str:
    payload = HealthReportCreate(
        address=address,
        animal_type=animal_type,
        affected_count=affected_count,
        death_count=death_count,
        symptom_ids=symptom_ids,
        condition_trend=condition_trend,
        animal_id=animal_id,
        herd_id=herd_id,
        description=description or f"{DEMO_DESCRIPTION_PREFIX} synthetic report for the {scenario} demo scenario.",
    )
    # Goes through the real submit_health_report() path -- real triage
    # evaluation, real validation, real insert -- so this is exactly what a
    # farmer's own submission would produce. We only backdate afterwards so
    # it falls inside the detection engine's recent/baseline windows.
    response = health_report_service.submit_health_report(reporter_id, payload)
    backdated = (_now() - timedelta(days=days_ago)).isoformat()
    supabase.table("health_reports").update(
        {"created_at": backdated, "updated_at": backdated}
    ).eq("id", response.id).execute()
    return response.id


def seed(supabase) -> None:
    reporter_id = _get_demo_reporter_id(supabase)
    symptom_ids = _get_symptom_ids(supabase, ["FEVER", "LETHARGY"])
    locations = _get_or_create_locations(supabase, DEMO_LOCATIONS)
    addresses = _address_by_village(DEMO_LOCATIONS)

    north = addresses["Demo Village North"]
    east = addresses["Demo Village East"]
    south = addresses["Demo Village South"]

    created = []

    # Scenario 1: SYMPTOM_CLUSTER -- several reports, same village, sharing
    # a symptom, within the engine's 14-day cluster window.
    for i, days_ago in enumerate([1, 3, 6, 9]):
        created.append(
            _submit_backdated_report(
                supabase, reporter_id, address=north, days_ago=days_ago,
                animal_type="CATTLE", affected_count=3, death_count=0,
                symptom_ids=[symptom_ids["FEVER"]], condition_trend="WORSENING",
                scenario="symptom cluster",
            )
        )

    # Scenario 2: HIGH_MORTALITY -- elevated deaths at one village within
    # the same recent window.
    for i, days_ago in enumerate([2, 5, 8]):
        created.append(
            _submit_backdated_report(
                supabase, reporter_id, address=east, days_ago=days_ago,
                animal_type="GOAT", affected_count=6, death_count=2,
                symptom_ids=[symptom_ids["LETHARGY"]], condition_trend="WORSENING",
                scenario="high mortality",
            )
        )

    # Scenario 3: UNUSUAL_INCREASE -- a small, quiet baseline, then a burst
    # of recent reports well above it.
    created.append(
        _submit_backdated_report(
            supabase, reporter_id, address=south, days_ago=20,
            animal_type="SHEEP", affected_count=2, death_count=0,
            symptom_ids=[symptom_ids["FEVER"]], condition_trend="STABLE",
            scenario="unusual increase baseline",
        )
    )
    for i, days_ago in enumerate([1, 2, 3, 4]):
        created.append(
            _submit_backdated_report(
                supabase, reporter_id, address=south, days_ago=days_ago,
                animal_type="SHEEP", affected_count=3, death_count=0,
                symptom_ids=[symptom_ids["FEVER"]], condition_trend="STABLE",
                scenario="unusual increase spike",
            )
        )

    print(f"Inserted {len(created)} demo health_reports across {len(locations)} demo locations.")

    # Re-run detection now that timestamps are backdated correctly -- the
    # detection that ran automatically during each insert above saw the
    # report at "now", before backdating, so it needs a fresh pass to
    # produce accurate windows/report counts.
    touched = surveillance_engine.run_detection(location_id=None)
    print(f"Early-warning engine produced/refreshed {len(touched)} alert(s):")
    for alert in touched:
        print(f"  - {alert['alert_type']} ({alert['risk_level']}, score={alert['risk_score']:.0f}) "
              f"at location {alert['location_id']}: {alert['report_count']} report(s)")


def _get_or_create_animal(supabase, *, owner_id: str, location_id: str, animal_type: str,
                           name_or_tag: str, approximate_age_years: int = None) -> str:
    existing = (
        supabase.table("animals").select("id").eq("owner_id", owner_id).eq("name_or_tag", name_or_tag).limit(1).execute()
    )
    if existing.data:
        return existing.data[0]["id"]
    row = {
        "owner_id": owner_id, "location_id": location_id, "animal_type": animal_type,
        "name_or_tag": name_or_tag, "approximate_age_years": approximate_age_years,
    }
    return supabase.table("animals").insert(row).execute().data[0]["id"]


def _get_or_create_herd(supabase, *, owner_id: str, location_id: str, animal_type: str,
                         herd_name: str, total_count: int) -> str:
    existing = (
        supabase.table("herds").select("id").eq("owner_id", owner_id).eq("herd_name", herd_name).limit(1).execute()
    )
    if existing.data:
        return existing.data[0]["id"]
    row = {
        "owner_id": owner_id, "location_id": location_id, "animal_type": animal_type,
        "herd_name": herd_name, "total_count": total_count,
    }
    return supabase.table("herds").insert(row).execute().data[0]["id"]


def _get_or_create_facility(supabase, *, name: str, facility_type: str, location_id: str, notes: str) -> str:
    existing = supabase.table("facilities").select("id").eq("name", name).limit(1).execute()
    if existing.data:
        return existing.data[0]["id"]
    row = {"name": name, "facility_type": facility_type, "location_id": location_id, "notes": notes}
    return supabase.table("facilities").insert(row).execute().data[0]["id"]


def _extend_district_coverage(get_fn, set_fn, profile_id: str, new_districts: list) -> None:
    """set_vet_districts/set_official_districts are replace-all (see
    geo_service.py) -- calling them with only the new districts would wipe
    out a real vet/official's existing coverage (e.g. a real veterinarian's
    actual service district). This unions the existing list with the new
    demo districts instead, so it is genuinely additive."""
    existing = set(get_fn(profile_id))
    set_fn(profile_id, sorted(existing | set(new_districts)))


def seed_broader_scenario(supabase) -> None:
    """Broadens the demo dataset beyond the three alert-triggering
    scenarios in seed() above: a second district with ordinary/"everyday"
    case volume across the MEDIUM/HIGH/URGENT triage range (this system's
    minimum symptom severity weight is 3, which always triggers at least a
    MEDIUM result -- see triage_engine.py's rule 4 -- so a true LOW result
    does not occur through the normal single-symptom-required flow with the
    current reference symptom data; this is a pre-existing characteristic
    of the triage rules/reference data, not something this script works
    around), an animal- and a herd-linked report, vaccination/treatment
    records, two reference facilities, and one report taken through the
    full case lifecycle (assistance requested -> claimed -> diagnostic
    referral -> field visit note -> official escalation) so every
    role's workflow has at least one real, populated example to look at.

    Reuses the same real accounts/service-layer functions as seed() -- no
    fake profiles are ever created (a profile requires a real Supabase Auth
    user, which this script correctly never fabricates). If your database
    doesn't yet have a real VETERINARIAN/OFFICIAL/PARA_VET account, this
    step raises a clear error explaining which role to sign up first,
    rather than skipping the lifecycle demo silently.
    """
    reporter_id = _get_demo_reporter_id(supabase)
    vet_id = _get_profile_id(supabase, "VETERINARIAN")
    official_id = _get_profile_id(supabase, "OFFICIAL")
    para_vet_id = _get_profile_id(supabase, "PARA_VET")
    symptom_ids = _get_symptom_ids(
        supabase, ["FEVER", "LETHARGY", "LAMENESS", "DIFFICULTY_BREATHING", "COUGHING", "NASAL_DISCHARGE", "WEAKNESS"]
    )
    locations = _get_or_create_locations(supabase, DEMO_DISTRICT_TWO_LOCATIONS)
    west = locations["Demo Village West"]
    central = locations["Demo Village Central"]
    addresses = _address_by_village(DEMO_DISTRICT_TWO_LOCATIONS)
    west_addr = addresses["Demo Village West"]
    central_addr = addresses["Demo Village Central"]

    # Additively extend real coverage into the new demo district(s) -- never
    # replaces a real vet/official's existing service area/jurisdiction.
    _extend_district_coverage(geo_service.get_vet_districts, geo_service.set_vet_districts, vet_id,
                               ["Demo District", "Demo District Two"])
    _extend_district_coverage(geo_service.get_official_districts, geo_service.set_official_districts, official_id,
                               ["Demo District", "Demo District Two"])

    animal_id = _get_or_create_animal(
        supabase, owner_id=reporter_id, location_id=west, animal_type="CATTLE",
        name_or_tag="Demo Cow A", approximate_age_years=4,
    )
    herd_id = _get_or_create_herd(
        supabase, owner_id=reporter_id, location_id=central, animal_type="GOAT",
        herd_name="Demo Herd Central", total_count=18,
    )
    dispensary_id = _get_or_create_facility(
        supabase, name="Demo District Two Veterinary Dispensary", facility_type="DISPENSARY",
        location_id=west, notes="Reference facility seeded for demo purposes.",
    )
    lab_id = _get_or_create_facility(
        supabase, name="Demo District Two Diagnostic Laboratory", facility_type="LABORATORY",
        location_id=central, notes="Reference facility seeded for demo purposes.",
    )

    everyday = f"{DEMO_DESCRIPTION_PREFIX} routine report — everyday case volume for Demo District Two."
    _submit_backdated_report(
        supabase, reporter_id, address=west_addr, days_ago=25, animal_type="BUFFALO",
        affected_count=1, death_count=0, symptom_ids=[symptom_ids["LETHARGY"]],
        condition_trend="STABLE", scenario="everyday", description=everyday,
    )
    _submit_backdated_report(
        supabase, reporter_id, address=west_addr, days_ago=15, animal_type="GOAT",
        affected_count=2, death_count=0, symptom_ids=[symptom_ids["LAMENESS"]],
        condition_trend="STABLE", scenario="everyday", description=everyday,
    )
    # The lifecycle-demo report: URGENT, linked to a specific animal.
    lifecycle_report_id = _submit_backdated_report(
        supabase, reporter_id, address=west_addr, days_ago=5, animal_type="CATTLE",
        affected_count=4, death_count=1, symptom_ids=[symptom_ids["DIFFICULTY_BREATHING"]],
        condition_trend="STABLE", animal_id=animal_id, scenario="lifecycle demo",
        description=(
            f"{DEMO_DESCRIPTION_PREFIX} full case-lifecycle demo report: links to a specific animal, "
            "requests veterinary assistance, is claimed, gets a diagnostic referral, a field visit "
            "note, and an official escalation."
        ),
    )
    _submit_backdated_report(
        supabase, reporter_id, address=central_addr, days_ago=26, animal_type="SHEEP",
        affected_count=1, death_count=0, symptom_ids=[symptom_ids["WEAKNESS"]],
        condition_trend="IMPROVING", scenario="everyday", description=everyday,
    )
    _submit_backdated_report(
        supabase, reporter_id, address=central_addr, days_ago=16, animal_type="POULTRY",
        affected_count=2, death_count=0, symptom_ids=[symptom_ids["FEVER"]],
        condition_trend="STABLE", scenario="everyday", description=everyday,
    )
    _submit_backdated_report(
        supabase, reporter_id, address=central_addr, days_ago=6, animal_type="GOAT",
        affected_count=3, death_count=0, symptom_ids=[symptom_ids["COUGHING"], symptom_ids["NASAL_DISCHARGE"]],
        condition_trend="STABLE", herd_id=herd_id, scenario="everyday",
        description=f"{DEMO_DESCRIPTION_PREFIX} routine report — everyday case volume for Demo District Two, linked to a herd record.",
    )

    # Vaccination / treatment history -- no notifications are generated by
    # these (see care_service.py), just reference records for the animal's
    # and herd's own history pages.
    care_service.create_vaccination(vet_id, VaccinationCreate(
        animal_id=animal_id, vaccine_name="FMD Vaccine",
        vaccination_date=(date.today() - timedelta(days=40)),
        next_due_date=(date.today() + timedelta(days=150)),
        notes="Routine annual FMD vaccination.",
    ))
    care_service.create_vaccination(vet_id, VaccinationCreate(
        herd_id=herd_id, vaccine_name="PPR Vaccine",
        vaccination_date=(date.today() - timedelta(days=35)),
        next_due_date=(date.today() + timedelta(days=170)),
        notes="Herd-level PPR vaccination administered during a routine visit.",
    ))

    # Full case lifecycle on the URGENT report -- exercises every role's
    # real workflow end to end (this also generates the same in-app
    # notifications the real endpoints would).
    health_report_service.request_assistance(lifecycle_report_id, reporter_id)
    vet_case_service.claim_case(lifecycle_report_id, vet_id)
    care_service.create_treatment(vet_id, "VETERINARIAN", TreatmentCreate(
        animal_id=animal_id, related_report_id=lifecycle_report_id,
        treatment_date=date.today() - timedelta(days=4),
        treatment_description="Supportive care and fluids administered following veterinary review; monitoring respiratory symptoms.",
        notes="Follow-up scheduled if condition does not improve within 48 hours.",
    ))
    referral = diagnostic_service.request_referral(lifecycle_report_id, vet_id, DiagnosticReferralCreate(
        facility_id=lab_id, sample_type="Blood sample",
        notes="Requested given respiratory distress and one fatality in the group.",
    ))
    diagnostic_service.update_referral_status(lifecycle_report_id, referral.id, vet_id, DiagnosticReferralStatusUpdate(
        status="RESULT_AVAILABLE",
        result_notes="Sample analysis did not identify a specific pathogen; continue supportive care and clinical monitoring based on presenting symptoms.",
    ))
    health_report_service.add_field_visit_note(
        lifecycle_report_id, para_vet_id,
        "Visited the farm; the affected animal is isolated, kept hydrated, and resting comfortably. "
        "Owner has been advised to monitor breathing closely and report any change immediately.",
    )
    escalation_service.create_escalation(lifecycle_report_id, vet_id, CaseEscalationCreate(
        reason="Rapid respiratory distress with one fatality already recorded in this group; requesting "
               "official awareness and support coordinating a wider check in the area.",
    ))

    surveillance_engine.run_detection(location_id=west)
    surveillance_engine.run_detection(location_id=central)
    print(
        "Broader demo scenario seeded: Demo District Two (2 locations, 6 reports spanning "
        "MEDIUM/HIGH/URGENT), 1 animal, 1 herd, 2 vaccination records, 1 treatment record, "
        "2 facilities, and a full case lifecycle (assistance -> claim -> diagnostic referral -> "
        "field visit note -> escalation) on one URGENT report."
    )


DEMO_SYNTHETIC_PASSWORD = "Demo@12345"

# A third district, exclusively covered by brand-new synthetic vet/official
# accounts below (never the real ones) -- kept apart from the districts
# above so it's a clean, standalone demonstration of district-scoped
# notification routing (see seed_synthetic_identities_scenario()'s docstring).
DEMO_DISTRICT_THREE_LOCATION = {
    "village": "Demo Village Yonder", "block": "Demo Block Three",
    "district": "Demo District Three", "state": "Demo State Three",
}

# (key, email, full_name, role, phone, home village or None, preferred_language)
# Emails use the IANA-reserved, non-deliverable .test TLD (RFC 2606) and
# full_name is always prefixed "[DEMO] <Role> --" so these are unambiguously
# synthetic, never mistaken for a real account -- but the password is real,
# so each one is genuinely loginable for demo/testing purposes.
SYNTHETIC_IDENTITIES = [
    ("farmer_priya", "demo.farmer.priya@sih2026-demo.test", "[DEMO] Farmer -- Priya Sharma",
     "FARMER", "+91-90000-00001", "Demo Village North", "en"),
    ("farmer_arjun", "demo.farmer.arjun@sih2026-demo.test", "[DEMO] Farmer -- Arjun Mehta",
     "FARMER", "+91-90000-00002", "Demo Village West", "hi"),
    ("farmer_lakshmi", "demo.farmer.lakshmi@sih2026-demo.test", "[DEMO] Farmer -- Lakshmi Reddy",
     "FARMER", "+91-90000-00003", "Demo Village Yonder", "te"),
    ("vet_kavya", "demo.vet.kavya@sih2026-demo.test", "[DEMO] Vet -- Dr. Kavya Nair",
     "VETERINARIAN", "+91-90000-00004", None, "en"),
    ("vet_rahul", "demo.vet.rahul@sih2026-demo.test", "[DEMO] Vet -- Dr. Rahul Verma",
     "VETERINARIAN", "+91-90000-00005", None, "en"),
    ("vet_meera", "demo.vet.meera@sih2026-demo.test", "[DEMO] Vet -- Dr. Meera Iyer",
     "VETERINARIAN", "+91-90000-00006", None, "en"),
    ("official_suresh", "demo.official.suresh@sih2026-demo.test", "[DEMO] Official -- Suresh Kumar",
     "OFFICIAL", "+91-90000-00007", None, "en"),
    ("paravet_anita", "demo.paravet.anita@sih2026-demo.test", "[DEMO] Para-vet -- Anita Joshi",
     "PARA_VET", "+91-90000-00008", None, "en"),
]


def _get_or_create_synthetic_identity(supabase, *, email: str, password: str, full_name: str,
                                       role: str, phone: str, location_id, preferred_language: str) -> str:
    """Creates a real, genuinely-loginable Supabase Auth user + matching
    profile for one synthetic demo identity, or reuses one that already
    exists -- matched by full_name, which is unique among these demo
    identities -- so re-running this is safe and idempotent. Unlike every
    other identity this script touches, these are not real accounts a
    developer signed up: they're clearly synthetic (see SYNTHETIC_IDENTITIES
    above) but fully functional, e.g. for a grader to log in as."""
    existing = supabase.table("profiles").select("id").eq("full_name", full_name).limit(1).execute()
    if existing.data:
        return existing.data[0]["id"]

    try:
        created = supabase.auth.admin.create_user({
            "email": email, "password": password, "email_confirm": True,
        })
        user_id = created.user.id
    except Exception:
        # Most likely this email was already registered by an earlier,
        # partially-completed run of this function (e.g. the auth user was
        # created but the profile insert below didn't finish) -- look up the
        # existing auth user instead of failing, so this stays idempotent.
        match = next((u for u in supabase.auth.admin.list_users() if u.email == email), None)
        if match is None:
            raise
        user_id = match.id

    supabase.table("profiles").insert({
        "id": user_id, "full_name": full_name, "role": role,
        "preferred_language": preferred_language, "location_id": location_id,
        "phone_number": phone,
    }).execute()
    return user_id


def seed_synthetic_identities_scenario(supabase) -> None:
    """Adds 8 brand-new, clearly-synthetic-but-genuinely-loginable demo
    accounts (3 farmers, 3 veterinarians, 1 official, 1 para-vet -- see
    SYNTHETIC_IDENTITIES) and a third demo district ("Demo District Three")
    exclusively covered by two of them (vet_meera, official_suresh) -- never
    the real veterinarian/official from seed_broader_scenario() above. This
    makes it possible to actually demonstrate, not just assert, that the
    real district-scoped notification/routing logic
    (geo_service._recipients_covering_district) correctly excludes a real
    veterinarian/official who does not cover a given district once at least
    one other profile of that role does.

    Everything here is additive and safe to re-run: identities are reused by
    full_name (see _get_or_create_synthetic_identity), locations are reused
    by village name, and the report/lifecycle batch below is skipped
    entirely if it was already seeded (matched by its distinctive
    description prefix), so this never creates duplicate reports on a
    second run. Existing accounts and data (real or previously-seeded demo
    data) are never modified.
    """
    locations = _get_or_create_locations(
        supabase, DEMO_LOCATIONS + DEMO_DISTRICT_TWO_LOCATIONS + [DEMO_DISTRICT_THREE_LOCATION]
    )
    yonder = locations["Demo Village Yonder"]
    yonder_addr = DEMO_DISTRICT_THREE_LOCATION

    ids = {}
    for key, email, full_name, role, phone, village_name, lang in SYNTHETIC_IDENTITIES:
        ids[key] = _get_or_create_synthetic_identity(
            supabase, email=email, password=DEMO_SYNTHETIC_PASSWORD, full_name=full_name,
            role=role, phone=phone, location_id=(locations[village_name] if village_name else None),
            preferred_language=lang,
        )

    # Single-district, additive coverage for the new vets/official. These
    # are brand-new profiles with no prior coverage to preserve, but we still
    # union with whatever's there (rather than a blind set_*_districts call)
    # so re-running this is never destructive if a district was added by
    # some other means in between runs.
    for vet_key, district in (("vet_kavya", "Demo District"), ("vet_rahul", "Demo District Two"),
                               ("vet_meera", "Demo District Three")):
        _extend_district_coverage(geo_service.get_vet_districts, geo_service.set_vet_districts,
                                   ids[vet_key], [district])
    _extend_district_coverage(geo_service.get_official_districts, geo_service.set_official_districts,
                               ids["official_suresh"], ["Demo District Three"])

    marker = f"{DEMO_DESCRIPTION_PREFIX} district-exclusion demo report"
    already = supabase.table("health_reports").select("id").ilike("description", f"{marker}%").limit(1).execute()
    if already.data:
        print("Synthetic-identity demo reports already present -- skipping (idempotent).")
        return

    symptom_ids = _get_symptom_ids(supabase, ["LAMENESS", "FEVER", "VOMITING"])
    reporter_id = ids["farmer_lakshmi"]
    everyday = f"{DEMO_DESCRIPTION_PREFIX} routine report -- everyday case volume for Demo District Three."

    _submit_backdated_report(
        supabase, reporter_id, address=yonder_addr, days_ago=10, animal_type="CATTLE",
        affected_count=2, death_count=0, symptom_ids=[symptom_ids["LAMENESS"]],
        condition_trend="STABLE", scenario="Demo District Three everyday", description=everyday,
    )
    _submit_backdated_report(
        supabase, reporter_id, address=yonder_addr, days_ago=6, animal_type="GOAT",
        affected_count=1, death_count=0, symptom_ids=[symptom_ids["FEVER"]],
        condition_trend="IMPROVING", scenario="Demo District Three everyday", description=everyday,
    )
    lifecycle_report_id = _submit_backdated_report(
        supabase, reporter_id, address=yonder_addr, days_ago=3, animal_type="SHEEP",
        affected_count=3, death_count=1, symptom_ids=[symptom_ids["VOMITING"]],
        condition_trend="STABLE", scenario="district-exclusion demo",
        description=(
            f"{marker}: only the vet/official scoped to Demo District Three are notified/can "
            "claim this -- the real veterinarian and official, scoped elsewhere, are correctly excluded."
        ),
    )

    # Full request -> claim -> resolve lifecycle through the real service
    # layer (same functions the real API endpoints call), which exercises
    # the real district-scoped notification routing: only Dr. Meera (the
    # only vet covering Demo District Three) and the para-vets (always
    # unscoped) get notified -- never the real veterinarian/official.
    health_report_service.request_assistance(lifecycle_report_id, reporter_id)
    vet_case_service.claim_case(lifecycle_report_id, ids["vet_meera"])
    vet_case_service.update_status(lifecycle_report_id, ids["vet_meera"], CaseStatusUpdate(status="RESOLVED"))

    print(
        "Synthetic-identity demo scenario seeded: 8 new loginable [DEMO] accounts "
        f"(3 farmers, 3 vets, 1 official, 1 para-vet; password '{DEMO_SYNTHETIC_PASSWORD}', emails on "
        "the non-deliverable @sih2026-demo.test domain), Demo District Three (exclusively covered by "
        "the new vet/official, demonstrating real routing-exclusion of the real vet/official), and a "
        "3-report district-exclusion demonstration ending in a resolved case."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--yes", action="store_true",
        help="Required confirmation flag -- this writes real rows to the configured Supabase project.",
    )
    parser.add_argument(
        "--skip-broader", action="store_true",
        help=(
            "Skip seed_broader_scenario() (Demo District Two: everyday case volume, animal/herd-linked "
            "reports, vaccination/treatment records, facilities, and the full case-lifecycle demo). "
            "Useful if your database doesn't yet have real VETERINARIAN/OFFICIAL/PARA_VET accounts."
        ),
    )
    parser.add_argument(
        "--skip-synthetic-identities", action="store_true",
        help=(
            "Skip seed_synthetic_identities_scenario() (8 new loginable [DEMO] accounts across 3 "
            "districts plus a district-exclusion routing demo in a new Demo District Three). Never "
            "touches existing accounts/data; safe to run even if this has run before (idempotent)."
        ),
    )
    args = parser.parse_args()
    if not args.yes:
        raise SystemExit(
            "This inserts demo data into the database your backend/.env points at "
            "(development only). Re-run with --yes to confirm."
        )

    supabase = get_supabase_admin()
    seed(supabase)
    if not args.skip_broader:
        seed_broader_scenario(supabase)
    if not args.skip_synthetic_identities:
        seed_synthetic_identities_scenario(supabase)


if __name__ == "__main__":
    main()
