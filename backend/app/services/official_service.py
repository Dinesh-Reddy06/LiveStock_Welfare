"""
Data-access/aggregation layer for the Official/Public Health dashboard:
summary counts, the early-warning alert queue, one alert's full detail
(including its contributing reports, minus any farmer-identifying fields),
alert status management, and community-level trends/analytics.

Everything here reads REAL `health_reports`/`alerts` data — nothing is
mocked or duplicated. Alert *generation* itself lives in
surveillance_engine.py; this module only reads/presents/manages what that
engine has already written, plus triggers a manual recompute.

PHASE 6 (Smart Geographic Routing & Jurisdiction Management): every function
here now takes the calling official's `official_id` and scopes its result
to that official's assigned jurisdiction districts (see geo_service.py).
The fallback is the same shape as vet_case_service's: an official with no
configured jurisdiction is "unscoped" and sees everything, exactly as
before this phase, so an existing Official account is never locked out.
`get_alert_detail`/`update_alert_status` additionally *enforce* this — a
scoped official asking for an alert outside their districts gets a plain
404 (not a 403), the same "don't even reveal it exists" pattern already
used elsewhere in this backend for cross-account access (see
health_report_service). `recompute_all_alerts` is the one exception to
"scope the query": the detection engine itself always runs system-wide
(it's shared infrastructure other officials rely on too — narrowing it to
one caller's districts would leave other officials' alerts stale), but the
list handed back to THIS caller is still filtered to their jurisdiction.
"""
from collections import defaultdict
from datetime import timedelta
from typing import Dict, List, Optional, Set

from app.core.supabase_client import get_supabase_admin
from app.models.reference import LocationOut
from app.models.surveillance import (
    AlertDetail,
    AlertListItem,
    AnimalTypeCount,
    BlockRisk,
    ContributingReportSummary,
    DailyCount,
    DashboardSummary,
    DistrictRisk,
    GeospatialRiskData,
    LocationCount,
    SeverityCount,
    SymptomCount,
    TrendsData,
    VillageRisk,
)
from app.services import geo_service, surveillance_engine
from app.services.surveillance_engine import now_utc, parse_timestamp

_LEVEL_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
_ACTIVE_ALERT_STATUSES = ("ACTIVE", "INVESTIGATING")
_ACTIVE_CASE_STATUSES = ("UNDER_REVIEW", "INVESTIGATING")
_SEVERE_TRIAGE_LEVELS = ("HIGH", "URGENT")
_VALID_ALERT_STATUSES = ("ACTIVE", "INVESTIGATING", "RESOLVED")

RECENT_ACTIVITY_DAYS = 7
TRENDS_LOOKBACK_DAYS = 30
TOP_SYMPTOMS_LIMIT = 8
RECENT_ALERTS_LIMIT = 5


class OfficialError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _fetch_locations_map(location_ids: Set[str]) -> Dict[str, LocationOut]:
    location_ids = {lid for lid in location_ids if lid}
    if not location_ids:
        return {}
    supabase = get_supabase_admin()
    result = (
        supabase.table("locations")
        .select("id,village,block,district,state")
        .in_("id", list(location_ids))
        .execute()
    )
    return {row["id"]: LocationOut(**row) for row in (result.data or [])}


def _to_alert_list_item(row: dict, locations: Dict[str, LocationOut]) -> AlertListItem:
    return AlertListItem(
        id=row["id"],
        alert_type=row["alert_type"],
        risk_level=row["risk_level"],
        risk_score=float(row["risk_score"]),
        status=row["status"],
        location=locations.get(row["location_id"]),
        description=row["description"],
        report_count=row.get("report_count", 0),
        window_start=row.get("window_start"),
        window_end=row.get("window_end"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _sort_by_severity_then_recency(rows: List[dict]) -> List[dict]:
    return sorted(rows, key=lambda r: (_LEVEL_RANK.get(r["risk_level"], 0), r["created_at"]), reverse=True)


def _jurisdiction_location_ids(official_id: str) -> Optional[Set[str]]:
    """None means "unscoped" (no jurisdiction configured -> no filtering,
    the compatibility fallback). Otherwise, the set of location ids that
    fall within the official's assigned jurisdiction districts — every
    filter in this module works in terms of location_id, since that's what
    `health_reports`/`alerts` actually carry."""
    districts = geo_service.get_official_districts(official_id)
    if not districts:
        return None
    supabase = get_supabase_admin()
    rows = (
        supabase.table("locations").select("id,district").in_("district", districts).execute().data or []
    )
    return {row["id"] for row in rows}


def get_dashboard_summary(official_id: str) -> DashboardSummary:
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)
    reports = (
        supabase.table("health_reports").select("id,location_id,status,triage_level,created_at").execute().data or []
    )
    if allowed is not None:
        reports = [r for r in reports if r["location_id"] in allowed]
    cutoff = now_utc() - timedelta(days=RECENT_ACTIVITY_DAYS)
    recent_reports = [r for r in reports if parse_timestamp(r["created_at"]) >= cutoff]
    active_cases = [r for r in reports if r["status"] in _ACTIVE_CASE_STATUSES]
    high_urgent = [r for r in reports if r.get("triage_level") in _SEVERE_TRIAGE_LEVELS]

    alert_rows = supabase.table("alerts").select("*").execute().data or []
    if allowed is not None:
        alert_rows = [a for a in alert_rows if a["location_id"] in allowed]
    active_alerts = [a for a in alert_rows if a["status"] in _ACTIVE_ALERT_STATUSES]
    top_alerts = _sort_by_severity_then_recency(alert_rows)[:RECENT_ALERTS_LIMIT]
    locations = _fetch_locations_map({a["location_id"] for a in top_alerts})

    return DashboardSummary(
        total_reports=len(reports),
        recent_reports_7d=len(recent_reports),
        active_cases=len(active_cases),
        high_urgent_reports=len(high_urgent),
        active_alerts=len(active_alerts),
        recent_alerts=[_to_alert_list_item(a, locations) for a in top_alerts],
    )


def list_alerts(official_id: str, status: Optional[str] = None) -> List[AlertListItem]:
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)
    query = supabase.table("alerts").select("*")
    if status:
        query = query.eq("status", status)
    rows = query.execute().data or []
    if allowed is not None:
        rows = [r for r in rows if r["location_id"] in allowed]
    rows = _sort_by_severity_then_recency(rows)
    locations = _fetch_locations_map({r["location_id"] for r in rows})
    return [_to_alert_list_item(r, locations) for r in rows]


def get_alert_detail(official_id: str, alert_id: str) -> AlertDetail:
    supabase = get_supabase_admin()
    row = supabase.table("alerts").select("*").eq("id", alert_id).maybe_single().execute()
    if not row or not row.data:
        raise OfficialError(404, "Alert not found.")
    alert = row.data

    allowed = _jurisdiction_location_ids(official_id)
    if allowed is not None and alert["location_id"] not in allowed:
        # Same treatment as any other cross-account access in this backend:
        # a plain 404, not a 403 — an official outside a district must not
        # be able to tell "this alert exists but isn't mine" from "this
        # alert doesn't exist" just by trying an id/URL.
        raise OfficialError(404, "Alert not found.")

    location = _fetch_locations_map({alert["location_id"]}).get(alert["location_id"])

    linked = supabase.table("alert_reports").select("report_id").eq("alert_id", alert_id).execute()
    report_ids = [link["report_id"] for link in (linked.data or [])]
    reports: List[dict] = []
    if report_ids:
        reports = (
            supabase.table("health_reports")
            .select("id,animal_type,affected_count,death_count,triage_level,condition_trend,created_at")
            .in_("id", report_ids)
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )

    return AlertDetail(
        id=alert["id"],
        alert_type=alert["alert_type"],
        risk_level=alert["risk_level"],
        risk_score=float(alert["risk_score"]),
        status=alert["status"],
        location=location,
        description=alert["description"],
        signals=alert.get("signals") or [],
        report_count=alert.get("report_count", len(reports)),
        window_start=alert.get("window_start"),
        window_end=alert.get("window_end"),
        contributing_reports=[ContributingReportSummary(**r) for r in reports],
        created_at=alert["created_at"],
        updated_at=alert["updated_at"],
    )


def update_alert_status(official_id: str, alert_id: str, status: str) -> AlertDetail:
    if status not in _VALID_ALERT_STATUSES:
        raise OfficialError(422, f"status must be one of {_VALID_ALERT_STATUSES}")
    # Reuses get_alert_detail's own existence + jurisdiction check (404 for
    # both "doesn't exist" and "not yours") instead of duplicating it here.
    get_alert_detail(official_id, alert_id)
    supabase = get_supabase_admin()
    supabase.table("alerts").update({"status": status}).eq("id", alert_id).execute()
    return get_alert_detail(official_id, alert_id)


def recompute_all_alerts(official_id: str) -> List[AlertListItem]:
    """Manual full re-scan (POST /official/alerts/recompute) — every
    location with recent activity, not just one. Useful right after
    seeding demo data, or to refresh alerts on demand during a live demo.

    The detection engine itself always runs system-wide regardless of the
    calling official's jurisdiction — it's shared infrastructure that other
    officials' dashboards also depend on, so narrowing the *scan* to one
    caller's districts would leave alerts stale for everyone else. Only the
    list returned to THIS caller is filtered to their jurisdiction."""
    touched = surveillance_engine.run_detection(location_id=None)
    allowed = _jurisdiction_location_ids(official_id)
    if allowed is not None:
        touched = [row for row in touched if row["location_id"] in allowed]
    locations = _fetch_locations_map({row["location_id"] for row in touched})
    items = [_to_alert_list_item(row, locations) for row in touched]
    return _sort_alert_items(items)


def _sort_alert_items(items: List[AlertListItem]) -> List[AlertListItem]:
    return sorted(items, key=lambda a: (_LEVEL_RANK.get(a.risk_level, 0), a.created_at), reverse=True)


def get_trends(official_id: str) -> TrendsData:
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)
    window_start = now_utc() - timedelta(days=TRENDS_LOOKBACK_DAYS)
    cutoff = window_start.isoformat()
    reports = (
        supabase.table("health_reports")
        .select("id,location_id,animal_type,triage_level,created_at")
        .gte("created_at", cutoff)
        .execute()
        .data
        or []
    )
    if allowed is not None:
        reports = [r for r in reports if r["location_id"] in allowed]

    by_date: Dict[str, int] = defaultdict(int)
    severity: Dict[str, int] = defaultdict(int)
    animal_type: Dict[str, int] = defaultdict(int)
    loc_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {"report_count": 0, "high_urgent_count": 0})

    for r in reports:
        by_date[parse_timestamp(r["created_at"]).date().isoformat()] += 1
        severity[r.get("triage_level") or "UNKNOWN"] += 1
        animal_type[r["animal_type"]] += 1
        loc = loc_counts[r["location_id"]]
        loc["report_count"] += 1
        if r.get("triage_level") in _SEVERE_TRIAGE_LEVELS:
            loc["high_urgent_count"] += 1

    report_ids = [r["id"] for r in reports]
    symptom_counts: Dict[str, int] = defaultdict(int)
    if report_ids:
        symptom_rows = (
            supabase.table("report_symptoms")
            .select("report_id,symptoms(code)")
            .in_("report_id", report_ids)
            .execute()
            .data
            or []
        )
        for row in symptom_rows:
            symptom = row.get("symptoms")
            if symptom:
                symptom_counts[symptom["code"]] += 1

    locations = _fetch_locations_map(set(loc_counts.keys()))
    location_distribution = [
        LocationCount(location=locations[lid], report_count=c["report_count"], high_urgent_count=c["high_urgent_count"])
        for lid, c in loc_counts.items()
        if lid in locations
    ]
    location_distribution.sort(key=lambda item: item.report_count, reverse=True)

    top_symptoms = [
        SymptomCount(code=code, count=count)
        for code, count in sorted(symptom_counts.items(), key=lambda kv: kv[1], reverse=True)[:TOP_SYMPTOMS_LIMIT]
    ]

    # Zero-fill every day in the window, not just the days that happened to
    # have a report. Otherwise a handful of scattered report-days render as
    # a couple of very wide, near-solid bars on the Trends page instead of a
    # readable day-by-day trend (see TimeSeriesChart.tsx on the frontend).
    today = now_utc().date()
    all_dates = [
        (window_start.date() + timedelta(days=i)).isoformat() for i in range((today - window_start.date()).days + 1)
    ]
    reports_over_time = [DailyCount(date=d, count=by_date.get(d, 0)) for d in all_dates]

    return TrendsData(
        window_days=TRENDS_LOOKBACK_DAYS,
        reports_over_time=reports_over_time,
        severity_distribution=[SeverityCount(level=k, count=v) for k, v in severity.items()],
        top_symptoms=top_symptoms,
        animal_type_distribution=[AnimalTypeCount(animal_type=k, count=v) for k, v in animal_type.items()],
        location_distribution=location_distribution,
    )


# ---------------------------------------------------------------------------
# req #17: Geospatial Risk Mapping -- village -> block -> district rollup of
# real report/alert activity, ranked by a simple explainable risk score.
# See GeospatialRiskData's own docstring in app/models/surveillance.py for
# why this is a hierarchy/ranking rather than a map (no reliable
# coordinates in this deployment).
# ---------------------------------------------------------------------------

_RISK_REPORT_WEIGHT = 1.0
_RISK_HIGH_URGENT_WEIGHT = 2.0
_RISK_ACTIVE_ALERT_WEIGHT = 5.0


def get_geospatial_risk(official_id: str) -> GeospatialRiskData:
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)
    window_start = now_utc() - timedelta(days=TRENDS_LOOKBACK_DAYS)

    reports = (
        supabase.table("health_reports")
        .select("id,location_id,triage_level,created_at")
        .gte("created_at", window_start.isoformat())
        .execute()
        .data
        or []
    )
    if allowed is not None:
        reports = [r for r in reports if r["location_id"] in allowed]

    alert_rows = supabase.table("alerts").select("location_id,status").execute().data or []
    if allowed is not None:
        alert_rows = [a for a in alert_rows if a["location_id"] in allowed]

    per_location_reports: Dict[str, int] = defaultdict(int)
    per_location_high_urgent: Dict[str, int] = defaultdict(int)
    for r in reports:
        per_location_reports[r["location_id"]] += 1
        if r.get("triage_level") in _SEVERE_TRIAGE_LEVELS:
            per_location_high_urgent[r["location_id"]] += 1

    per_location_active_alerts: Dict[str, int] = defaultdict(int)
    for a in alert_rows:
        if a["status"] in _ACTIVE_ALERT_STATUSES:
            per_location_active_alerts[a["location_id"]] += 1

    location_ids = set(per_location_reports) | set(per_location_active_alerts)
    locations = _fetch_locations_map(location_ids)

    def _risk(report_count: int, high_urgent_count: int, active_alert_count: int) -> float:
        return (
            report_count * _RISK_REPORT_WEIGHT
            + high_urgent_count * _RISK_HIGH_URGENT_WEIGHT
            + active_alert_count * _RISK_ACTIVE_ALERT_WEIGHT
        )

    villages: List[VillageRisk] = []
    for lid in location_ids:
        loc = locations.get(lid)
        if loc is None:
            continue
        report_count = per_location_reports.get(lid, 0)
        high_urgent_count = per_location_high_urgent.get(lid, 0)
        active_alert_count = per_location_active_alerts.get(lid, 0)
        if report_count == 0 and active_alert_count == 0:
            continue
        villages.append(
            VillageRisk(
                village=loc.village,
                district=loc.district,
                block=loc.block,
                report_count=report_count,
                high_urgent_count=high_urgent_count,
                active_alert_count=active_alert_count,
                risk_score=_risk(report_count, high_urgent_count, active_alert_count),
            )
        )

    districts_map: Dict[str, Dict[str, List[VillageRisk]]] = defaultdict(lambda: defaultdict(list))
    for v in villages:
        districts_map[v.district][v.block or ""].append(v)

    district_risks: List[DistrictRisk] = []
    for district, blocks_map in districts_map.items():
        blocks: List[BlockRisk] = []
        for block_key, block_villages in blocks_map.items():
            block_villages.sort(key=lambda v: v.risk_score, reverse=True)
            blocks.append(
                BlockRisk(
                    block=block_key or None,
                    report_count=sum(v.report_count for v in block_villages),
                    high_urgent_count=sum(v.high_urgent_count for v in block_villages),
                    active_alert_count=sum(v.active_alert_count for v in block_villages),
                    risk_score=sum(v.risk_score for v in block_villages),
                    villages=block_villages,
                )
            )
        blocks.sort(key=lambda b: b.risk_score, reverse=True)
        district_risks.append(
            DistrictRisk(
                district=district,
                rank=0,  # filled in below, once sorted
                report_count=sum(b.report_count for b in blocks),
                high_urgent_count=sum(b.high_urgent_count for b in blocks),
                active_alert_count=sum(b.active_alert_count for b in blocks),
                risk_score=sum(b.risk_score for b in blocks),
                blocks=blocks,
            )
        )

    district_risks.sort(key=lambda d: d.risk_score, reverse=True)
    for i, d in enumerate(district_risks, start=1):
        d.rank = i

    return GeospatialRiskData(window_days=TRENDS_LOOKBACK_DAYS, has_coordinates=False, districts=district_risks)
