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

from app.core import cache
from app.core.parallel import gather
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
    StateRisk,
    SymptomCount,
    TrendsData,
    VillageRisk,
)
from app.models.weather import EnvironmentalTrends
from app.services import geo_service, location_reference, surveillance_engine, weather_service
from app.services.surveillance_engine import now_utc, parse_timestamp

_LEVEL_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
_ACTIVE_ALERT_STATUSES = ("ACTIVE", "INVESTIGATING")
_ACTIVE_CASE_STATUSES = ("UNDER_REVIEW", "INVESTIGATING")
_SEVERE_TRIAGE_LEVELS = ("HIGH", "URGENT")
# Mirrors weather_service's PRECISION_* values -- how precise a stored
# location coordinate is. Kept as a plain tuple here so this module does not
# import the weather service just to validate a label.
_COORDINATE_PRECISIONS = ("EXACT", "DISTRICT", "STATE")
_VALID_ALERT_STATUSES = ("ACTIVE", "INVESTIGATING", "RESOLVED")

RECENT_ACTIVITY_DAYS = 7
TRENDS_LOOKBACK_DAYS = 30
TOP_SYMPTOMS_LIMIT = 8
RECENT_ALERTS_LIMIT = 5

# Environmental trends share the disease-trend window ON PURPOSE — the two
# are meant to be read against each other on the same screen. An alias, not
# a second independently tunable constant.
ENVIRONMENT_LOOKBACK_DAYS = TRENDS_LOOKBACK_DAYS


class OfficialError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _fetch_locations_map(location_ids: Set[str]) -> Dict[str, LocationOut]:
    """Resolve location ids to rows, serving whatever is already cached.

    PERFORMANCE: every list view in this module (alerts, trends, geospatial
    risk) needs these rows purely for display, and they were re-fetched on
    every request. `locations` rows are never mutated once written — see
    geo_service.get_or_create_location, which only ever inserts — so caching
    them by id is safe, and a warm request skips this round trip entirely.
    Only the ids the cache could not serve are fetched.
    """
    rows = geo_service.get_location_rows(location_ids)
    return {location_id: LocationOut(**row) for location_id, row in rows.items()}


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
    `health_reports`/`alerts` actually carry.

    PERFORMANCE: this is two Supabase round trips (the official's
    jurisdiction rows, then the locations inside those districts) and it ran
    on EVERY official endpoint before that endpoint's own queries. It is now
    cached per official for a short window, and invalidated whenever a new
    location is created (which is the only thing that can add an id to an
    existing jurisdiction — see geo_service.get_or_create_location).
    """
    hit, cached_ids = cache.get_cached_jurisdiction(official_id)
    if hit:
        return cached_ids

    districts = geo_service.get_official_districts(official_id)
    if not districts:
        cache.cache_jurisdiction(official_id, None)
        return None

    supabase = get_supabase_admin()
    rows = (
        supabase.table("locations").select("id,district").in_("district", districts).execute().data or []
    )
    location_ids = {row["id"] for row in rows}
    cache.cache_jurisdiction(official_id, location_ids)
    return location_ids


def _scoped(query, allowed: Optional[Set[str]]):
    """Push jurisdiction scoping into the SQL query instead of filtering the
    rows in Python afterwards.

    Every function here used to fetch the whole table and then drop the rows
    outside the caller's districts, which meant transferring every other
    district's data across the network on every request. An unscoped
    official (`allowed is None`) still sees everything, unchanged.
    """
    if allowed is None:
        return query
    if not allowed:
        # A scoped official whose districts contain no locations at all —
        # an empty `in_` list is not a valid filter, so short-circuit with a
        # predicate that cannot match instead of fetching the whole table.
        return query.in_("location_id", ["00000000-0000-0000-0000-000000000000"])
    return query.in_("location_id", list(allowed))


def get_dashboard_summary(official_id: str) -> DashboardSummary:
    """Summary counts plus the most severe/recent alerts for this official.

    PERFORMANCE: this used to fetch the ENTIRE `health_reports` table and the
    ENTIRE `alerts` table with no filter at all, then do the jurisdiction
    scoping, the 7-day window and every count in Python. It now scopes both
    reads in SQL and issues them concurrently, so the endpoint costs roughly
    one round trip instead of two sequential ones plus the jurisdiction
    lookup. The counts themselves stay in Python deliberately: turning each
    into its own COUNT query would mean five more round trips, and round-trip
    latency — not Postgres time — is what dominates at this data scale.
    """
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)

    reports, alert_rows = gather(
        lambda: _scoped(
            supabase.table("health_reports").select("id,location_id,status,triage_level,created_at"),
            allowed,
        )
        .execute()
        .data
        or [],
        lambda: _scoped(supabase.table("alerts").select("*"), allowed).execute().data or [],
    )

    cutoff = now_utc() - timedelta(days=RECENT_ACTIVITY_DAYS)
    recent_reports = [r for r in reports if parse_timestamp(r["created_at"]) >= cutoff]
    active_cases = [r for r in reports if r["status"] in _ACTIVE_CASE_STATUSES]
    high_urgent = [r for r in reports if r.get("triage_level") in _SEVERE_TRIAGE_LEVELS]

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
    query = _scoped(supabase.table("alerts").select("*"), allowed)
    if status:
        query = query.eq("status", status)
    rows = _sort_by_severity_then_recency(query.execute().data or [])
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

    # Independent of each other: the alert's own location row (usually
    # already cached) and the list of reports linked to it.
    location_map, linked = gather(
        lambda: _fetch_locations_map({alert["location_id"]}),
        lambda: supabase.table("alert_reports").select("report_id").eq("alert_id", alert_id).execute(),
    )
    location = location_map.get(alert["location_id"])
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
    # Scoped in SQL rather than fetched whole and filtered in Python.
    reports = (
        _scoped(
            supabase.table("health_reports")
            .select("id,location_id,animal_type,triage_level,created_at")
            .gte("created_at", cutoff),
            allowed,
        )
        .execute()
        .data
        or []
    )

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


def get_environmental_trends(official_id: str) -> EnvironmentalTrends:
    """Weather/environmental context for the official Trends & Analytics
    screen, over the SAME window as get_trends() above.

    Why the same window matters: the whole point of putting environmental
    data on this page is that an official can read it against the disease
    and symptom trends immediately above it — "reports of lameness climbed
    in the second week, and wet-ground conditions were present on eleven
    days across four villages" is a surveillance observation. Two different
    windows would make that comparison quietly wrong, so
    ENVIRONMENT_LOOKBACK_DAYS is deliberately an alias rather than a second
    knob someone can tune independently.

    PERFORMANCE: one scoped query, no N+1. Jurisdiction is pushed into SQL
    by _scoped() exactly like every other read in this module, so an
    official never pulls another district's observations across the network.
    The aggregation itself is pure Python over the returned rows
    (weather_service.summarize_environment_history) — at this data scale a
    round trip costs far more than the arithmetic.

    NEVER RAISES on weather trouble: this reads stored observations only. It
    makes no external provider call, so there is nothing here that a slow or
    unreachable Open-Meteo can delay. A jurisdiction with no observations on
    file gets an explicit, honest "nothing recorded yet" payload rather than
    an error or an invented series.
    """
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)
    cutoff = (now_utc() - timedelta(days=ENVIRONMENT_LOOKBACK_DAYS)).isoformat()

    rows = (
        _scoped(
            supabase.table("weather_observations")
            .select("location_id,observed_at,temperature,humidity,rainfall,weather_condition")
            .gte("observed_at", cutoff),
            allowed,
        )
        .execute()
        .data
        or []
    )

    return weather_service.summarize_environment_history(
        rows,
        window_days=ENVIRONMENT_LOOKBACK_DAYS,
        jurisdiction_location_count=len(allowed) if allowed is not None else None,
    )


# ---------------------------------------------------------------------------
# Geospatial risk rollup: village -> block -> district.
#
# Aggregation, not propagation. Two rules keep this honest, and they mirror
# the surveillance engine's own design (see its module docstring):
#
#  1. A village's risk is driven by INDEPENDENT HOUSEHOLDS, not raw report
#     volume. One farmer filing ten reports is one farm; scoring by report
#     count would let a single household turn their village red, which is
#     exactly the conflation the community engine exists to prevent.
#  2. A district is NOT the sum of its villages' severity. What makes a
#     district a district-level concern is SPREAD — several separate
#     villages showing activity — so the district score adds an explicit
#     spread term rather than inheriting one bad village's number.
# ---------------------------------------------------------------------------

# Village-level weights.
_RISK_REPORTER_WEIGHT = 2.0       # per independent household reporting
_RISK_HIGH_URGENT_WEIGHT = 2.0    # per individually severe report
_RISK_ACTIVE_ALERT_WEIGHT = 5.0   # per active community alert (already gated
                                  # on independent corroboration upstream)

# District-level spread: points per village beyond the first that is
# carrying a community alert. One affected village is a village problem;
# several is a district problem.
_RISK_SPREAD_WEIGHT = 8.0


def get_geospatial_risk(official_id: str) -> GeospatialRiskData:
    supabase = get_supabase_admin()
    allowed = _jurisdiction_location_ids(official_id)
    window_start = now_utc() - timedelta(days=TRENDS_LOOKBACK_DAYS)

    # Two independent scoped reads, issued concurrently. `alerts` was
    # previously fetched in full, unscoped and unfiltered.
    reports, alert_rows = gather(
        lambda: _scoped(
            supabase.table("health_reports")
            .select("id,reporter_id,location_id,triage_level,created_at")
            .gte("created_at", window_start.isoformat()),
            allowed,
        )
        .execute()
        .data
        or [],
        lambda: _scoped(
            supabase.table("alerts")
            .select("location_id,status,risk_level")
            .in_("status", list(_ACTIVE_ALERT_STATUSES)),
            allowed,
        )
        .execute()
        .data
        or [],
    )

    per_location_reports: Dict[str, int] = defaultdict(int)
    per_location_high_urgent: Dict[str, int] = defaultdict(int)
    # Independent households per location — the primary risk driver below.
    per_location_reporters: Dict[str, Set[str]] = defaultdict(set)
    for r in reports:
        location_id = r["location_id"]
        per_location_reports[location_id] += 1
        per_location_reporters[location_id].add(r.get("reporter_id") or f"unknown:{r['id']}")
        if r.get("triage_level") in _SEVERE_TRIAGE_LEVELS:
            per_location_high_urgent[location_id] += 1

    # `alert_rows` is already restricted to active statuses by the query above.
    per_location_active_alerts: Dict[str, int] = defaultdict(int)
    per_location_alert_level: Dict[str, str] = {}
    for a in alert_rows:
        location_id = a["location_id"]
        per_location_active_alerts[location_id] += 1
        # Keep the most severe active level per location; the map colours
        # from this rather than inventing its own severity.
        level = a.get("risk_level")
        if level and _LEVEL_RANK.get(level, 0) >= _LEVEL_RANK.get(
            per_location_alert_level.get(location_id, ""), -1
        ):
            per_location_alert_level[location_id] = level

    location_ids = set(per_location_reports) | set(per_location_active_alerts)
    locations = _fetch_locations_map(location_ids)

    def _risk(reporter_count: int, high_urgent_count: int, active_alert_count: int) -> float:
        """A village's risk, weighted by independent households rather than
        by how many reports were filed."""
        return (
            reporter_count * _RISK_REPORTER_WEIGHT
            + high_urgent_count * _RISK_HIGH_URGENT_WEIGHT
            + active_alert_count * _RISK_ACTIVE_ALERT_WEIGHT
        )

    # Coordinates live on the `locations` row itself (filled in by weather
    # geocoding -- see weather_service._persist_coordinates) and are NOT part
    # of the cached LocationOut projection, so read them once, in bulk, here.
    coordinates = _fetch_location_coordinates(location_ids)

    villages: List[VillageRisk] = []
    for lid in location_ids:
        loc = locations.get(lid)
        if loc is None:
            continue
        point = coordinates.get(lid) or (None, None, None)
        report_count = per_location_reports.get(lid, 0)
        reporter_count = len(per_location_reporters.get(lid, ()))
        high_urgent_count = per_location_high_urgent.get(lid, 0)
        active_alert_count = per_location_active_alerts.get(lid, 0)
        if report_count == 0 and active_alert_count == 0:
            continue
        villages.append(
            VillageRisk(
                village=loc.village,
                district=loc.district,
                latitude=point[0],
                longitude=point[1],
                coordinate_precision=point[2],
                block=loc.block,
                report_count=report_count,
                reporter_count=reporter_count,
                high_urgent_count=high_urgent_count,
                active_alert_count=active_alert_count,
                max_alert_level=per_location_alert_level.get(lid),
                risk_score=_risk(reporter_count, high_urgent_count, active_alert_count),
            )
        )

    # Districts are keyed by (state, district): district names repeat across
    # India, so grouping on the name alone would merge two real districts.
    village_state: Dict[str, str] = {}
    for lid, loc in locations.items():
        village_state[f"{loc.district}|{loc.village}"] = loc.state

    districts_map: Dict[tuple, Dict[str, List[VillageRisk]]] = defaultdict(lambda: defaultdict(list))
    for v in villages:
        state_name = village_state.get(f"{v.district}|{v.village}", "")
        districts_map[(state_name, v.district)][v.block or ""].append(v)

    district_risks: List[DistrictRisk] = []
    for (state_name, district), blocks_map in districts_map.items():
        blocks: List[BlockRisk] = []
        for block_key, block_villages in blocks_map.items():
            block_villages.sort(key=lambda v: v.risk_score, reverse=True)
            blocks.append(
                BlockRisk(
                    block=block_key or None,
                    report_count=sum(v.report_count for v in block_villages),
                    reporter_count=sum(v.reporter_count for v in block_villages),
                    high_urgent_count=sum(v.high_urgent_count for v in block_villages),
                    active_alert_count=sum(v.active_alert_count for v in block_villages),
                    max_alert_level=_worst_level(v.max_alert_level for v in block_villages),
                    risk_score=sum(v.risk_score for v in block_villages),
                    villages=block_villages,
                )
            )
        blocks.sort(key=lambda b: b.risk_score, reverse=True)
        district_villages = [v for b in blocks for v in b.villages]
        affected_villages = [v for v in district_villages if v.active_alert_count > 0]
        # Spread term: a district carrying alerts in several separate
        # villages is escalating in a way one bad village is not. Counted
        # beyond the first, so a single affected village adds nothing here
        # and the district simply reflects that village.
        spread_bonus = max(0, len(affected_villages) - 1) * _RISK_SPREAD_WEIGHT
        district_risks.append(
            DistrictRisk(
                district=district,
                state=state_name,
                rank=0,  # filled in below, once sorted
                report_count=sum(b.report_count for b in blocks),
                reporter_count=sum(b.reporter_count for b in blocks),
                high_urgent_count=sum(b.high_urgent_count for b in blocks),
                active_alert_count=sum(b.active_alert_count for b in blocks),
                village_count=len(district_villages),
                affected_village_count=len(affected_villages),
                max_alert_level=_worst_level(b.max_alert_level for b in blocks),
                risk_score=sum(b.risk_score for b in blocks) + spread_bonus,
                blocks=blocks,
            )
        )

    district_risks.sort(key=lambda d: d.risk_score, reverse=True)
    for i, d in enumerate(district_risks, start=1):
        d.rank = i

    has_coordinates = any(v.latitude is not None and v.longitude is not None for v in villages)
    return GeospatialRiskData(
        window_days=TRENDS_LOOKBACK_DAYS,
        has_coordinates=has_coordinates,
        districts=district_risks,
        states=_roll_up_states(district_risks),
    )


def _worst_level(levels) -> Optional[str]:
    """The most severe community alert level among children, or None.

    Severity propagates UPWARD for display only — an area is shown as at
    least as serious as its worst part. It never propagates downward, and it
    never invents a level where no alert exists.
    """
    ranked = [level for level in levels if level]
    if not ranked:
        return None
    return max(ranked, key=lambda level: _LEVEL_RANK.get(level, 0))


def _fetch_location_coordinates(location_ids: Set[str]) -> Dict[str, tuple]:
    """(latitude, longitude, precision) per location, for locations that
    have a coordinate.

    Deliberately excludes rows where either coordinate is null: a partial
    coordinate is not a position, and the map must not place a marker it
    cannot justify.

    The PRECISION travels with the point because most of these coordinates
    are not the village's own. Small Indian villages frequently cannot be
    geocoded at all, so a location's stored coordinate may be its district's
    or its state's centroid (see weather_service's resolution ladder). The
    map draws those differently and says so -- an approximate marker
    presented as a precise one would be the map lying about where an
    outbreak is, which is the one thing a surveillance map must never do.
    A coordinate with no precision label reads as EXACT -- the same reading
    `weather_service._resolve_coordinates` gives it, and the conservative one
    for a value somebody entered deliberately. Dropping a real coordinate off
    a surveillance map because it lacks a label would be the worse error. New
    rows cannot reach that state anyway: the constraint added in
    `add_coordinate_precision_and_backfill_state_centroids` requires the two
    to travel together.
    """
    if not location_ids:
        return {}
    supabase = get_supabase_admin()
    rows = (
        supabase.table("locations")
        .select("id,latitude,longitude,coordinate_precision")
        .in_("id", list(location_ids))
        .execute()
        .data
        or []
    )
    out: Dict[str, tuple] = {}
    for row in rows:
        latitude, longitude = row.get("latitude"), row.get("longitude")
        precision = row.get("coordinate_precision")
        if latitude is None or longitude is None:
            continue
        if precision not in _COORDINATE_PRECISIONS:
            precision = "EXACT"
        out[row["id"]] = (float(latitude), float(longitude), precision)
    return out


def _roll_up_states(district_risks: List[DistrictRisk]) -> List[StateRisk]:
    """Group ranked districts into their States/UTs for the national map view.

    Same principle as the district rollup one level up: a state is not the
    sum of its districts' severity. SPREAD across districts is the
    state-level signal, so the score adds a term for each district beyond the
    first that is carrying an active alert.

    State centroids come from the bundled reference data and are used only to
    position a marker.
    """
    by_state: Dict[str, List[DistrictRisk]] = defaultdict(list)
    for district in district_risks:
        by_state[district.state or "Unknown"].append(district)

    states: List[StateRisk] = []
    for state_name, districts in by_state.items():
        districts.sort(key=lambda d: d.risk_score, reverse=True)
        affected = [d for d in districts if d.active_alert_count > 0]
        spread_bonus = max(0, len(affected) - 1) * _RISK_SPREAD_WEIGHT
        centroid = location_reference.state_centroid(state_name)
        states.append(
            StateRisk(
                state=state_name,
                rank=0,  # filled in below, once sorted
                latitude=centroid[0] if centroid else None,
                longitude=centroid[1] if centroid else None,
                report_count=sum(d.report_count for d in districts),
                reporter_count=sum(d.reporter_count for d in districts),
                high_urgent_count=sum(d.high_urgent_count for d in districts),
                active_alert_count=sum(d.active_alert_count for d in districts),
                district_count=len(districts),
                affected_district_count=len(affected),
                max_alert_level=_worst_level(d.max_alert_level for d in districts),
                risk_score=sum(d.risk_score for d in districts) + spread_bonus,
                districts=districts,
            )
        )

    states.sort(key=lambda s: s.risk_score, reverse=True)
    for index, state in enumerate(states, start=1):
        state.rank = index
    return states
