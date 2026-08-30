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

USAGE
-----
Run from the `backend/` directory (so `.env` resolves the same way it does
for the FastAPI app) with the `--yes` flag as a deliberate confirmation:

    cd backend
    python -m scripts.seed_demo_surveillance_data --yes

Safe to run more than once — it looks for its own demo locations by name
before creating new ones, so re-running adds more synthetic reports to the
same demo villages rather than endlessly multiplying locations.

CLEANUP
-------
Demo rows are ordinary rows, so removal is ordinary SQL, e.g.:

    delete from health_reports where description like '[DEMO DATA]%';
    delete from locations where village like 'Demo Village%';
    -- (alerts/alert_reports referencing only-demo reports can then be
    --  cleared with the Official dashboard's alert status controls, or
    --  by re-running POST /official/alerts/recompute afterwards.)
"""
import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/

from app.core.supabase_client import get_supabase_admin  # noqa: E402
from app.models.health_report import HealthReportCreate  # noqa: E402
from app.services import health_report_service, surveillance_engine  # noqa: E402

DEMO_DESCRIPTION_PREFIX = "[DEMO DATA]"

# Three villages, one per detector, so each early-warning scenario is
# unambiguous to point at on the dashboard.
DEMO_LOCATIONS = [
    {"village": "Demo Village North", "block": "Demo Block", "district": "Demo District", "state": "Demo State"},
    {"village": "Demo Village East", "block": "Demo Block", "district": "Demo District", "state": "Demo State"},
    {"village": "Demo Village South", "block": "Demo Block", "district": "Demo District", "state": "Demo State"},
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_or_create_demo_locations(supabase) -> dict:
    """Returns {village_name: location_id}, reusing existing demo locations
    by name so re-running this script doesn't pile up duplicates."""
    ids = {}
    for loc in DEMO_LOCATIONS:
        existing = (
            supabase.table("locations").select("id").eq("village", loc["village"]).limit(1).execute()
        )
        if existing.data:
            ids[loc["village"]] = existing.data[0]["id"]
            continue
        inserted = supabase.table("locations").insert(loc).execute()
        ids[loc["village"]] = inserted.data[0]["id"]
    return ids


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


def _submit_backdated_report(supabase, reporter_id: str, *, location_id: str, days_ago: float,
                              animal_type: str, affected_count: int, death_count: int,
                              symptom_ids: list, condition_trend: str, scenario: str) -> str:
    payload = HealthReportCreate(
        location_id=location_id,
        animal_type=animal_type,
        affected_count=affected_count,
        death_count=death_count,
        symptom_ids=symptom_ids,
        condition_trend=condition_trend,
        description=f"{DEMO_DESCRIPTION_PREFIX} synthetic report for the {scenario} demo scenario.",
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
    locations = _get_or_create_demo_locations(supabase)

    north = locations["Demo Village North"]
    east = locations["Demo Village East"]
    south = locations["Demo Village South"]

    created = []

    # Scenario 1: SYMPTOM_CLUSTER -- several reports, same village, sharing
    # a symptom, within the engine's 14-day cluster window.
    for i, days_ago in enumerate([1, 3, 6, 9]):
        created.append(
            _submit_backdated_report(
                supabase, reporter_id, location_id=north, days_ago=days_ago,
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
                supabase, reporter_id, location_id=east, days_ago=days_ago,
                animal_type="GOAT", affected_count=6, death_count=2,
                symptom_ids=[symptom_ids["LETHARGY"]], condition_trend="WORSENING",
                scenario="high mortality",
            )
        )

    # Scenario 3: UNUSUAL_INCREASE -- a small, quiet baseline, then a burst
    # of recent reports well above it.
    created.append(
        _submit_backdated_report(
            supabase, reporter_id, location_id=south, days_ago=20,
            animal_type="SHEEP", affected_count=2, death_count=0,
            symptom_ids=[symptom_ids["FEVER"]], condition_trend="STABLE",
            scenario="unusual increase baseline",
        )
    )
    for i, days_ago in enumerate([1, 2, 3, 4]):
        created.append(
            _submit_backdated_report(
                supabase, reporter_id, location_id=south, days_ago=days_ago,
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--yes", action="store_true",
        help="Required confirmation flag -- this writes real rows to the configured Supabase project.",
    )
    args = parser.parse_args()
    if not args.yes:
        raise SystemExit(
            "This inserts demo data into the database your backend/.env points at "
            "(development only). Re-run with --yes to confirm."
        )

    supabase = get_supabase_admin()
    seed(supabase)


if __name__ == "__main__":
    main()
