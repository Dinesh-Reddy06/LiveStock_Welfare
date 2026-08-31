"""
Unified animal/herd health-history timeline (MAJOR PHASE 1, section B).

Assembles one chronological view from FOUR existing tables — health_reports,
vaccination_records, treatment_records, diagnostic_referrals — without
copying or duplicating any of them; each HistoryEvent just carries enough
to display itself plus (where relevant) a `related_report_id` so the
frontend can link straight through to the full case.

Authorization is delegated entirely to animal_service.get_animal_for_viewer
/ herd_service.get_herd_for_viewer (module-level docstrings there explain
the farmer-owns-it-or-vet/para-vet-professional-access rule) — this module
never re-implements or loosens that check.
"""
from datetime import date, datetime, time, timezone
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.history import AnimalHistory, HerdHistory, HistoryEvent
from app.services import animal_service, herd_service, profile_service


def _date_to_iso_datetime(value) -> str:
    """vaccination_date/treatment_date are plain `date` columns, but every
    other event's timestamp is a full timestamptz — normalize to midnight
    UTC on that date so all events sort correctly on one timeline."""
    if isinstance(value, str):
        parsed = date.fromisoformat(value)
    elif isinstance(value, date) and not isinstance(value, datetime):
        parsed = value
    else:
        return value  # already a full timestamp string/py object
    return datetime.combine(parsed, time.min, tzinfo=timezone.utc).isoformat()


def _display_name(profile_id: Optional[str]) -> Optional[str]:
    if not profile_id:
        return None
    profile = profile_service.get_profile(profile_id)
    return profile.full_name if profile else None


def _collect_events(animal_id: Optional[str], herd_id: Optional[str]) -> List[HistoryEvent]:
    supabase = get_supabase_admin()
    events: List[HistoryEvent] = []

    def _scope(query):
        return query.eq("animal_id", animal_id) if animal_id else query.eq("herd_id", herd_id)

    report_rows = _scope(supabase.table("health_reports").select("*")).execute().data or []
    for row in report_rows:
        events.append(
            HistoryEvent(
                id=row["id"],
                event_type="HEALTH_REPORT",
                occurred_at=row["created_at"],
                title=f"Health report — {row.get('triage_level') or 'triage pending'}",
                description=row.get("description"),
                status=row["status"],
                related_report_id=row["id"],
            )
        )

    vaccination_rows = _scope(supabase.table("vaccination_records").select("*")).execute().data or []
    for row in vaccination_rows:
        events.append(
            HistoryEvent(
                id=row["id"],
                event_type="VACCINATION",
                occurred_at=_date_to_iso_datetime(row["vaccination_date"]),
                title=f"Vaccination — {row['vaccine_name']}",
                description=row.get("notes"),
                recorded_by_name=_display_name(row.get("administered_by")),
            )
        )

    treatment_rows = _scope(supabase.table("treatment_records").select("*")).execute().data or []
    for row in treatment_rows:
        events.append(
            HistoryEvent(
                id=row["id"],
                event_type="TREATMENT",
                occurred_at=_date_to_iso_datetime(row["treatment_date"]),
                title=f"Treatment — {row['treatment_description']}",
                description=row.get("notes"),
                recorded_by_name=_display_name(row.get("provided_by")),
                related_report_id=row.get("related_report_id"),
            )
        )

    report_ids = [row["id"] for row in report_rows]
    if report_ids:
        referral_rows = (
            supabase.table("diagnostic_referrals").select("*").in_("report_id", report_ids).execute().data or []
        )
        for row in referral_rows:
            events.append(
                HistoryEvent(
                    id=row["id"],
                    event_type="DIAGNOSTIC_REFERRAL",
                    occurred_at=row["requested_at"],
                    title="Diagnostic referral",
                    description=row.get("notes") or row.get("result_notes"),
                    status=row["status"],
                    recorded_by_name=_display_name(row.get("requested_by")),
                    related_report_id=row.get("report_id"),
                )
            )

    events.sort(key=lambda e: e.occurred_at, reverse=True)
    return events


def get_animal_history(viewer_role: str, viewer_id: str, animal_id: str) -> AnimalHistory:
    animal = animal_service.get_animal_for_viewer(viewer_role, viewer_id, animal_id)
    return AnimalHistory(animal=animal, events=_collect_events(animal_id=animal_id, herd_id=None))


def get_herd_history(viewer_role: str, viewer_id: str, herd_id: str) -> HerdHistory:
    herd = herd_service.get_herd_for_viewer(viewer_role, viewer_id, herd_id)
    return HerdHistory(herd=herd, events=_collect_events(animal_id=None, herd_id=herd_id))
