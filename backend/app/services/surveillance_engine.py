"""
Community Disease Surveillance & Early Warning engine.

Analyzes REAL `health_reports` collectively (never a separate/fake dataset)
to spot patterns a single-report Triage Engine (app/services/triage_engine.py)
cannot see: several reports clustering in the same village, an unusual
spike in report volume, or an elevated mortality signal. This is a second,
distinct engine by design — the individual triage engine still evaluates
one report's urgency; this one asks "is something bigger happening across
reports in this area?" and, when the answer is yes, upserts a row into the
pre-existing `alerts` table (linking the contributing reports via
`alert_reports`).

Design notes:
  - Rule-based and explainable throughout, matching triage_engine.py's
    style — every alert carries a plain-language `description` plus a
    short `signals` list naming exactly which rule(s) fired and why.
  - "Area" = an exact `location_id` (a single village row in `locations`).
    Reports only ever cluster with other reports at the *same* location —
    simple, unambiguous, and matches the granularity `health_reports`
    already records. (Broader district/state grouping is used for the
    Official dashboard's read-only Trends view, not for alert generation.)
  - Three detectors, matching the three existing `alerts.alert_type`
    values exactly (no schema change to that CHECK constraint):
      SYMPTOM_CLUSTER   - several reports at one location share a symptom
                          within a recent window.
      HIGH_MORTALITY    - elevated deaths (absolute, or rate once a
                          minimum sample of affected animals makes the
                          rate meaningful) at one location within a
                          recent window.
      UNUSUAL_INCREASE   - report volume at one location spiked vs. its
                          own recent baseline.
    A concentration of HIGH/URGENT individual triage results is folded in
    as a *severity booster* on whichever detector fires, rather than
    invented as a fourth alert_type.
  - Thresholds below are constants, not magic numbers scattered through
    the code — tune them here for a real deployment; they were chosen to
    be reasonable for a hackathon-scale demo, not clinically validated.
  - Duplicate-avoidance: before inserting, each detector looks for an
    existing ACTIVE/INVESTIGATING alert of the same (alert_type,
    location_id) and updates it in place (refreshed score/description/
    signals/window, newly-contributing reports linked) instead of creating
    a second alert for the same ongoing cluster. A RESOLVED alert does not
    block a fresh one — a new outbreak after resolution is a new alert.
  - Called two ways: best-effort, synchronously, right after a farmer's
    report is saved (see health_report_service.submit_health_report) so
    alerts stay current with real activity; and on-demand via
    POST /official/alerts/recompute (app/routers/official.py) for a full
    re-scan, e.g. after seeding demo data or for a live demo.

Req #14: officials covering a new alert's district are notified once,
on the very first time it's created (never on a subsequent refresh of an
already-ACTIVE alert) — see _upsert_alert. Best-effort/non-blocking, the
same pattern used everywhere a notification is created in this backend.
"""
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set, Tuple

from app.core.supabase_client import get_supabase_admin
from app.services import geo_service, notification_service

logger = logging.getLogger(__name__)

# --- Tunable thresholds -----------------------------------------------------
# How far back a detection run looks at all. Covers both the "recent" and
# "baseline" windows used by the increase detector.
LOOKBACK_DAYS = 28

# Symptom-cluster / high-mortality detectors consider only the more recent
# slice of the lookback window — a shared symptom from a month ago isn't a
# live cluster.
CLUSTER_WINDOW_DAYS = 14
MIN_CLUSTER_REPORTS = 3          # at least this many reports at a location before a cluster is even considered
MIN_SHARED_SYMPTOM_REPORTS = 3   # at least this many *distinct* reports must share one symptom code

HIGH_MORTALITY_MIN_DEATHS = 3       # absolute deaths in the window, OR
HIGH_MORTALITY_MIN_RATE = 0.2       # >=20% aggregate mortality across the window's affected animals...
HIGH_MORTALITY_MIN_AFFECTED_FOR_RATE = 5  # ...but the rate is only trusted once at least this many
                                            # animals are accounted for — otherwise a single small
                                            # report (e.g. 1 death out of 2 affected = 50%) can look
                                            # like a community-level pattern on its own. A high enough
                                            # absolute death count still triggers regardless of sample
                                            # size, since a handful of real deaths is concerning either way.

INCREASE_RECENT_DAYS = 7
INCREASE_BASELINE_DAYS = LOOKBACK_DAYS - INCREASE_RECENT_DAYS  # the 21 days before the recent window
INCREASE_MIN_RECENT_REPORTS = 3     # floor so 1 report vs. 0 baseline doesn't "spike"
INCREASE_RATIO_THRESHOLD = 2.0      # recent weekly rate must be >= 2x the baseline weekly rate

# A cluster where this fraction (or more) of contributing reports are
# individually HIGH/URGENT gets its score boosted — this is how "multiple
# HIGH/URGENT reports in the same area" feeds in, without a 4th alert_type.
SEVERE_FRACTION_BOOST_THRESHOLD = 0.5
SEVERE_FRACTION_BOOST_POINTS = 20

_SEVERE_LEVELS = {"HIGH", "URGENT"}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_timestamp(value: str) -> datetime:
    # Postgres/PostgREST timestamps come back as ISO 8601; normalize a
    # trailing "Z" for Python versions where fromisoformat doesn't accept it.
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _score_to_level(score: float) -> str:
    # Matches alerts.risk_level's existing 3-value CHECK constraint
    # (LOW/MEDIUM/HIGH) — deliberately not the 4-value triage_level scale;
    # a community-level signal is a different measurement than one report's
    # urgency, so it gets its own scale rather than borrowing that one.
    if score >= 70:
        return "HIGH"
    if score >= 40:
        return "MEDIUM"
    return "LOW"


def _fetch_symptom_codes(report_ids: List[str]) -> Dict[str, List[str]]:
    if not report_ids:
        return {}
    supabase = get_supabase_admin()
    result = (
        supabase.table("report_symptoms")
        .select("report_id,symptoms(code)")
        .in_("report_id", report_ids)
        .execute()
    )
    mapping: Dict[str, List[str]] = defaultdict(list)
    for row in result.data or []:
        symptom = row.get("symptoms")
        if symptom:
            mapping[row["report_id"]].append(symptom["code"])
    return mapping


def _fetch_reports_by_location(location_id: Optional[str]) -> Dict[str, List[dict]]:
    """Every health_report from the last LOOKBACK_DAYS, grouped by
    location_id. When `location_id` is given, only that location's reports
    are fetched (the common case: a single new report just came in)."""
    supabase = get_supabase_admin()
    cutoff = (now_utc() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    query = (
        supabase.table("health_reports")
        .select("id,location_id,animal_type,affected_count,death_count,triage_level,created_at")
        .gte("created_at", cutoff)
    )
    if location_id:
        query = query.eq("location_id", location_id)
    result = query.execute()
    reports = result.data or []

    symptom_map = _fetch_symptom_codes([r["id"] for r in reports])
    for r in reports:
        r["symptom_codes"] = symptom_map.get(r["id"], [])
        r["_created_dt"] = parse_timestamp(r["created_at"])

    by_location: Dict[str, List[dict]] = defaultdict(list)
    for r in reports:
        by_location[r["location_id"]].append(r)
    return by_location


def _upsert_alert(
    location_id: str,
    alert_type: str,
    risk_level: str,
    risk_score: float,
    description: str,
    signals: List[str],
    contributing_reports: List[dict],
) -> dict:
    supabase = get_supabase_admin()
    report_ids = [r["id"] for r in contributing_reports]
    window_start = min(r["_created_dt"] for r in contributing_reports).isoformat()
    window_end = max(r["_created_dt"] for r in contributing_reports).isoformat()

    existing = (
        supabase.table("alerts")
        .select("id")
        .eq("location_id", location_id)
        .eq("alert_type", alert_type)
        .in_("status", ["ACTIVE", "INVESTIGATING"])
        .execute()
    )
    payload = {
        "location_id": location_id,
        "alert_type": alert_type,
        "risk_level": risk_level,
        "risk_score": risk_score,
        "description": description,
        "report_count": len(report_ids),
        "window_start": window_start,
        "window_end": window_end,
        "signals": signals,
    }

    if existing.data:
        alert_id = existing.data[0]["id"]
        result = supabase.table("alerts").update(payload).eq("id", alert_id).execute()
        alert = result.data[0]
    else:
        payload["status"] = "ACTIVE"
        result = supabase.table("alerts").insert(payload).execute()
        alert = result.data[0]
        # Req #14: notify only on a genuinely NEW alert, never on a refresh
        # of an already-active one — otherwise every subsequent report at
        # the same location would re-notify every official for the same
        # ongoing cluster.
        try:
            district = None
            location_row = (
                supabase.table("locations").select("district").eq("id", location_id).maybe_single().execute()
            )
            if location_row and location_row.data:
                district = location_row.data.get("district")
            if district:
                officials = geo_service.officials_covering_district(district)
                notification_service.create_for_many(
                    officials,
                    "ALERT",
                    f"New {alert_type.replace('_', ' ').title()} alert in {district}",
                    description,
                    related_alert_id=alert["id"],
                )
        except Exception:  # noqa: BLE001 - notifications are best-effort, see module docstring
            logger.warning("Failed to notify officials of new alert at location %s", location_id, exc_info=True)

    # Link any newly-contributing reports (idempotent — skip ones already linked).
    linked = (
        supabase.table("alert_reports").select("report_id").eq("alert_id", alert["id"]).execute()
    )
    already_linked = {row["report_id"] for row in (linked.data or [])}
    new_links = [{"alert_id": alert["id"], "report_id": rid} for rid in report_ids if rid not in already_linked]
    if new_links:
        supabase.table("alert_reports").insert(new_links).execute()

    return alert


def _severe_boost(contributing: List[dict]) -> Tuple[int, Optional[str]]:
    severe = [r for r in contributing if r.get("triage_level") in _SEVERE_LEVELS]
    if not severe:
        return 0, None
    fraction = len(severe) / len(contributing)
    if fraction >= SEVERE_FRACTION_BOOST_THRESHOLD:
        return (
            SEVERE_FRACTION_BOOST_POINTS,
            f"{len(severe)} of {len(contributing)} contributing reports are individually HIGH or URGENT severity.",
        )
    return 0, None


def _location_label(location_id: str) -> str:
    supabase = get_supabase_admin()
    row = supabase.table("locations").select("village,district,state").eq("id", location_id).maybe_single().execute()
    if row and row.data:
        return f"{row.data['village']}, {row.data['district']}, {row.data['state']}"
    return "this area"


def _detect_symptom_cluster(location_id: str, reports: List[dict]) -> Optional[dict]:
    cutoff = now_utc() - timedelta(days=CLUSTER_WINDOW_DAYS)
    recent = [r for r in reports if r["_created_dt"] >= cutoff]
    if len(recent) < MIN_CLUSTER_REPORTS:
        return None

    code_to_report_ids: Dict[str, Set[str]] = defaultdict(set)
    for r in recent:
        for code in set(r["symptom_codes"]):
            code_to_report_ids[code].add(r["id"])
    if not code_to_report_ids:
        return None

    best_code, best_ids = max(code_to_report_ids.items(), key=lambda kv: len(kv[1]))
    if len(best_ids) < MIN_SHARED_SYMPTOM_REPORTS:
        return None

    contributing = [r for r in recent if r["id"] in best_ids]
    score = min(100.0, 30 + 10 * len(contributing))
    boost, boost_signal = _severe_boost(contributing)
    score = min(100.0, score + boost)

    signals = [f"{len(contributing)} reports in this area share the symptom '{best_code}' within the last {CLUSTER_WINDOW_DAYS} days."]
    if boost_signal:
        signals.append(boost_signal)

    description = (
        f"{len(contributing)} health reports from {_location_label(location_id)} in the last "
        f"{CLUSTER_WINDOW_DAYS} days report the symptom '{best_code}'. This pattern may indicate a "
        f"spreading condition affecting multiple animals in the area."
    )
    return _upsert_alert(location_id, "SYMPTOM_CLUSTER", _score_to_level(score), score, description, signals, contributing)


def _detect_high_mortality(location_id: str, reports: List[dict]) -> Optional[dict]:
    cutoff = now_utc() - timedelta(days=CLUSTER_WINDOW_DAYS)
    recent = [r for r in reports if r["_created_dt"] >= cutoff]
    contributing = [r for r in recent if r["death_count"] > 0]
    if not contributing:
        return None

    total_deaths = sum(r["death_count"] for r in contributing)
    total_affected = sum(r["affected_count"] for r in contributing) or 1
    rate = total_deaths / total_affected

    meets_absolute = total_deaths >= HIGH_MORTALITY_MIN_DEATHS
    meets_rate = total_affected >= HIGH_MORTALITY_MIN_AFFECTED_FOR_RATE and rate >= HIGH_MORTALITY_MIN_RATE
    if not meets_absolute and not meets_rate:
        return None

    score = min(100.0, 35 + total_deaths * 8 + rate * 40)
    boost, boost_signal = _severe_boost(contributing)
    score = min(100.0, score + boost)

    signals = [
        f"{total_deaths} death(s) among {total_affected} affected animal(s) across {len(contributing)} "
        f"report(s) in this area within the last {CLUSTER_WINDOW_DAYS} days ({rate:.0%} mortality)."
    ]
    if boost_signal:
        signals.append(boost_signal)

    description = (
        f"{total_deaths} deaths have been reported from {_location_label(location_id)} in the last "
        f"{CLUSTER_WINDOW_DAYS} days across {len(contributing)} report(s) — an aggregate mortality rate of "
        f"{rate:.0%} among {total_affected} affected animals. This is meaningfully elevated and may need "
        f"investigation."
    )
    return _upsert_alert(location_id, "HIGH_MORTALITY", _score_to_level(score), score, description, signals, contributing)


def _detect_unusual_increase(location_id: str, reports: List[dict]) -> Optional[dict]:
    recent_cutoff = now_utc() - timedelta(days=INCREASE_RECENT_DAYS)
    recent = [r for r in reports if r["_created_dt"] >= recent_cutoff]
    baseline = [r for r in reports if r["_created_dt"] < recent_cutoff]

    if len(recent) < INCREASE_MIN_RECENT_REPORTS:
        return None

    baseline_weekly_rate = len(baseline) / (INCREASE_BASELINE_DAYS / 7) if baseline else 0.0
    if baseline_weekly_rate > 0:
        triggered = len(recent) >= baseline_weekly_rate * INCREASE_RATIO_THRESHOLD
    else:
        # No prior activity at all at this location — the absolute floor
        # above (INCREASE_MIN_RECENT_REPORTS) is itself the signal.
        triggered = True

    if not triggered:
        return None

    score = min(100.0, 30 + 12 * len(recent))
    boost, boost_signal = _severe_boost(recent)
    score = min(100.0, score + boost)

    signals = [
        f"{len(recent)} reports in the last {INCREASE_RECENT_DAYS} days vs. a baseline rate of "
        f"{baseline_weekly_rate:.1f}/week over the previous {INCREASE_BASELINE_DAYS} days."
    ]
    if boost_signal:
        signals.append(boost_signal)

    description = (
        f"{_location_label(location_id)} has seen {len(recent)} health reports in the last "
        f"{INCREASE_RECENT_DAYS} days, a notable increase over its recent baseline. A sudden rise in "
        f"reporting can be an early signal of an emerging outbreak."
    )
    return _upsert_alert(location_id, "UNUSUAL_INCREASE", _score_to_level(score), score, description, signals, recent)


def run_detection(location_id: Optional[str] = None) -> List[dict]:
    """Run all three detectors. Pass a `location_id` to scope the scan to
    just that location (the normal, cheap path — called right after a
    report is submitted there); omit it to re-scan every location with any
    recent activity (used by the manual /official/alerts/recompute
    endpoint). Returns the alert rows that were created or refreshed."""
    by_location = _fetch_reports_by_location(location_id)
    touched: List[dict] = []
    for loc_id, loc_reports in by_location.items():
        for detector in (_detect_symptom_cluster, _detect_high_mortality, _detect_unusual_increase):
            alert = detector(loc_id, loc_reports)
            if alert:
                touched.append(alert)
    return touched
