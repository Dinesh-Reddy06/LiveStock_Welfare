"""
Community Disease Surveillance & Early Warning engine — the COMMUNITY half
of this system's risk logic.

Scope, and its hard separation from individual triage
-----------------------------------------------------
This engine asks a completely different question from the Individual Triage
Engine (app/services/triage_engine.py). Triage asks "how urgent is it in
THIS farmer's own animals?". This engine asks "is something happening across
this community that no single farmer could see?".

They are separate systems with separate inputs, separate scales and separate
thresholds, and one must never drive the other:

  * A farmer with 3 of 5 animals seriously ill is a real, legitimately HIGH
    INDIVIDUAL triage — and, on its own, is NOT community evidence at all.
    It is one household's emergency.
  * Community risk is a statement about INDEPENDENT SOURCES agreeing. Its
    fundamental unit is therefore the distinct reporter, never the report
    and never the animal.

That distinction is what this rewrite is about. The previous version counted
REPORTS: three reports from one farmer at their own village raised a
SYMPTOM_CLUSTER, and a single report carrying three deaths raised a
HIGH_MORTALITY — so one farmer having a bad week could turn their whole
village red on the officials' map. Every threshold below is now expressed in
distinct reporters, and no alert of any kind can be raised from a single
source (MIN_INDEPENDENT_REPORTERS).

How a community risk level is produced
--------------------------------------
1. Gather the location's reports in the lookback window and reduce them to
   community EVIDENCE (see CommunityEvidence): how many independent
   households reported, how many animals and deaths across those
   households, whether they describe the same symptom, how the recent rate
   compares to the location's own baseline, and over how many separate days
   activity persisted.
2. Score that evidence once, as a weighted composite (see _score_evidence).
   Every component contributes a plain-language line explaining what it
   added, so an official is never shown a bare number.
3. Decide which of the three alert types the evidence supports. All three
   share the same community risk score — the score is the community's risk,
   the type describes which pattern was recognised.

`alerts.risk_level` is LOW/MEDIUM/HIGH and `alerts.alert_type` is one of
SYMPTOM_CLUSTER/HIGH_MORTALITY/UNUSUAL_INCREASE — both are CHECK constraints
on the live table, so neither set is extended here. Note that the community
scale is deliberately NOT the four-value LOW/MEDIUM/HIGH/URGENT triage
scale: they measure different things, and sharing a scale would invite
exactly the conflation this module exists to prevent.

Duplicate-avoidance: before inserting, each alert type looks for an existing
ACTIVE/INVESTIGATING alert for the same (alert_type, location_id) and
refreshes it in place instead of creating a second one. A RESOLVED alert
does not block a fresh one — a new outbreak after resolution is a new alert.

Officials covering a new alert's district are notified once, when it is
first created, never on a refresh — see _upsert_alert.
"""
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set, Tuple

from app.core.supabase_client import get_supabase_admin
from app.services import geo_service, notification_service

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------

# How far back a detection run looks at all. Covers both the "recent" and
# "baseline" windows used by the increase detector.
LOOKBACK_DAYS = 28

# Cluster and mortality evidence is drawn from the more recent slice — a
# shared symptom from a month ago is history, not a live cluster.
CLUSTER_WINDOW_DAYS = 14

INCREASE_RECENT_DAYS = 7
INCREASE_BASELINE_DAYS = LOOKBACK_DAYS - INCREASE_RECENT_DAYS  # the 21 days before

# ---------------------------------------------------------------------------
# Gates — expressed in INDEPENDENT REPORTERS, never in reports
# ---------------------------------------------------------------------------

# The central rule of this module. Below two independent households there is
# no community signal, however severe the individual situation is: one
# farmer's reports describe one farm. This single constant is what stops an
# individual emergency from colouring a village, district or state.
MIN_INDEPENDENT_REPORTERS = 2

# A symptom cluster means independent households describing the SAME sign.
MIN_SHARED_SYMPTOM_REPORTERS = 2

# Mortality is community evidence only when deaths occur across more than
# one household. A single farmer losing several animals is a severe
# individual case (and triage will say so) — not a community pattern.
MIN_REPORTERS_WITH_DEATHS = 2
# ...and once that holds, one of these must also be true before mortality is
# treated as elevated rather than expected background loss.
HIGH_MORTALITY_MIN_DEATHS = 3
HIGH_MORTALITY_MIN_RATE = 0.2
# A rate is only meaningful once enough animals are accounted for; below
# this, 1 death in 2 animals reads as "50% mortality" and means nothing.
HIGH_MORTALITY_MIN_AFFECTED_FOR_RATE = 5

# An "unusual increase" compares a location against its OWN recent history.
INCREASE_RATIO_THRESHOLD = 2.0  # recent weekly rate >= 2x the baseline rate
# Floor so that "1 report this week vs 0 before" cannot read as a spike.
INCREASE_MIN_RECENT_REPORTERS = 2

# ---------------------------------------------------------------------------
# Scoring weights
#
# The composite is a weighted sum of independent lines of evidence, capped at
# 100. Independent sources carry the most weight by design: the requirement
# is that community risk rises with CORROBORATION, not with the volume one
# household can generate on its own. Every weight below is paired with the
# reason it exists; they are calibrated against the scenarios in
# tests/test_individual_vs_community.py rather than picked to hit a number.
# ---------------------------------------------------------------------------

# Independent households reporting at all — the dominant term.
_SOURCE_POINTS = {2: 15, 3: 22, 4: 28}
_SOURCE_POINTS_MAX = 35  # 5 or more

# Independent households describing the same symptom. Concordance across
# households is the difference between "several sick animals" and "one thing
# spreading".
_CONCORDANCE_POINTS = {2: 10, 3: 15}
_CONCORDANCE_POINTS_MAX = 20  # 4 or more

# Size of the affected population across those households.
_POPULATION_BANDS = ((50, 15), (20, 11), (10, 8), (5, 4))

# Deaths across independent households.
_MORTALITY_BANDS = ((10, 15), (5, 11), (3, 7), (1, 4))

# How far above its own baseline this location's reporting has moved.
_BASELINE_BANDS = ((4.0, 15), (3.0, 11), (2.0, 7))

# Activity spread over separate days rather than arriving in one burst.
_PERSISTENCE_BANDS = ((7, 10), (4, 7), (2, 4))

# Several independently-severe households raise the level, but severity
# alone never creates community risk without the sources above.
_SEVERITY_CONCENTRATION_POINTS = 10

# Score -> community risk level. Calibrated so that:
#   - two households with a shared symptom land in MEDIUM ("worth watching"),
#   - it takes roughly four or more independent households, or strong
#     mortality/baseline evidence on top of three, to reach HIGH.
COMMUNITY_HIGH_SCORE = 65
COMMUNITY_MEDIUM_SCORE = 35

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
    """Map a composite community score onto `alerts.risk_level`."""
    if score >= COMMUNITY_HIGH_SCORE:
        return "HIGH"
    if score >= COMMUNITY_MEDIUM_SCORE:
        return "MEDIUM"
    return "LOW"


def _band_points(value: float, bands: Tuple[Tuple[float, int], ...]) -> int:
    """First matching band's points, or 0. Bands are ordered high to low."""
    for threshold, points in bands:
        if value >= threshold:
            return points
    return 0


# ---------------------------------------------------------------------------
# Evidence gathering
# ---------------------------------------------------------------------------


@dataclass
class CommunityEvidence:
    """Everything the scorer needs about one location, in community terms.

    Note what is counted and what is not: the fields that drive the score are
    counts of DISTINCT REPORTERS. Raw report counts are kept only for display
    (`report_count` on the alert row) and for the baseline comparison, which
    is a location-against-itself measure where volume is the point.
    """

    location_id: str
    # Reports in the recent (cluster) window.
    recent_reports: List[dict] = field(default_factory=list)
    # Distinct households that reported in the recent window.
    distinct_reporters: int = 0
    # Animals and deaths, summed across those households.
    total_affected: int = 0
    total_deaths: int = 0
    # How many distinct households reported at least one death.
    reporters_with_deaths: int = 0
    # The symptom most households agree on, and how many agree.
    top_symptom: Optional[str] = None
    reporters_sharing_top_symptom: int = 0
    # Separate calendar days on which someone reported.
    active_days: int = 0
    # Independent households whose own report was individually HIGH/URGENT.
    severe_reporters: int = 0
    # Baseline comparison, in reports per week at this location.
    recent_weekly_rate: float = 0.0
    baseline_weekly_rate: float = 0.0
    recent_reporters_7d: int = 0

    @property
    def mortality_rate(self) -> float:
        return self.total_deaths / self.total_affected if self.total_affected else 0.0

    @property
    def baseline_ratio(self) -> float:
        """How many times its own baseline this location is now running at.
        0.0 when there is no baseline to compare against — absence of history
        is not evidence of a spike."""
        if self.baseline_weekly_rate <= 0:
            return 0.0
        return self.recent_weekly_rate / self.baseline_weekly_rate

    @property
    def has_independent_corroboration(self) -> bool:
        return self.distinct_reporters >= MIN_INDEPENDENT_REPORTERS


def _reporter_of(report: dict) -> str:
    """The household a report came from.

    Falls back to the report's own id when `reporter_id` is absent, which
    makes an unattributable report count as its own source rather than
    silently merging with others — conservative in the safe direction for a
    gate that requires MORE sources.
    """
    return report.get("reporter_id") or f"unknown:{report.get('id')}"


def _build_evidence(location_id: str, reports: List[dict]) -> CommunityEvidence:
    """Reduce a location's raw reports to community-level evidence."""
    cluster_cutoff = now_utc() - timedelta(days=CLUSTER_WINDOW_DAYS)
    recent_cutoff = now_utc() - timedelta(days=INCREASE_RECENT_DAYS)

    recent = [r for r in reports if r["_created_dt"] >= cluster_cutoff]
    evidence = CommunityEvidence(location_id=location_id, recent_reports=recent)
    if not recent:
        return evidence

    reporters = {_reporter_of(r) for r in recent}
    evidence.distinct_reporters = len(reporters)
    evidence.total_affected = sum(r.get("affected_count") or 0 for r in recent)
    evidence.total_deaths = sum(r.get("death_count") or 0 for r in recent)
    evidence.reporters_with_deaths = len(
        {_reporter_of(r) for r in recent if (r.get("death_count") or 0) > 0}
    )
    evidence.severe_reporters = len(
        {_reporter_of(r) for r in recent if r.get("triage_level") in _SEVERE_LEVELS}
    )
    evidence.active_days = len({r["_created_dt"].date() for r in recent})

    # Symptom concordance is measured in households, not reports: one farmer
    # filing the same symptom five times is one household's opinion.
    reporters_by_symptom: Dict[str, Set[str]] = defaultdict(set)
    for report in recent:
        for code in set(report.get("symptom_codes") or []):
            reporters_by_symptom[code].add(_reporter_of(report))
    if reporters_by_symptom:
        top_code, sharing = max(reporters_by_symptom.items(), key=lambda kv: len(kv[1]))
        evidence.top_symptom = top_code
        evidence.reporters_sharing_top_symptom = len(sharing)

    # Baseline comparison uses the full lookback window, split into the last
    # 7 days versus the 21 before it.
    recent_7d = [r for r in reports if r["_created_dt"] >= recent_cutoff]
    baseline = [r for r in reports if r["_created_dt"] < recent_cutoff]
    evidence.recent_reporters_7d = len({_reporter_of(r) for r in recent_7d})
    evidence.recent_weekly_rate = float(len(recent_7d))
    evidence.baseline_weekly_rate = (
        len(baseline) / (INCREASE_BASELINE_DAYS / 7) if baseline else 0.0
    )
    return evidence


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def _score_evidence(evidence: CommunityEvidence) -> Tuple[float, List[str]]:
    """Composite community risk score plus the plain-language reasons behind
    it. Returns (score, signals).

    Every component is additive and independently explainable — there is no
    hidden model here, and an official can always read exactly which lines of
    evidence produced the level they are being shown.
    """
    score = 0.0
    signals: List[str] = []

    # 1. Independent sources. The gate in assess_location guarantees >= 2.
    score += _SOURCE_POINTS.get(evidence.distinct_reporters, _SOURCE_POINTS_MAX)
    signals.append(
        f"{evidence.distinct_reporters} independent farms in this area reported in the last "
        f"{CLUSTER_WINDOW_DAYS} days."
    )

    # 2. Symptom concordance across households.
    if evidence.reporters_sharing_top_symptom >= MIN_SHARED_SYMPTOM_REPORTERS:
        score += _CONCORDANCE_POINTS.get(
            evidence.reporters_sharing_top_symptom, _CONCORDANCE_POINTS_MAX
        )
        signals.append(
            f"{evidence.reporters_sharing_top_symptom} of those farms independently report "
            f"'{evidence.top_symptom}'."
        )

    # 3. Size of the affected population across those households.
    population_points = _band_points(evidence.total_affected, _POPULATION_BANDS)
    if population_points:
        score += population_points
        signals.append(
            f"{evidence.total_affected} animals affected in total across those reports."
        )

    # 4. Mortality — only once deaths span independent households.
    if evidence.reporters_with_deaths >= MIN_REPORTERS_WITH_DEATHS:
        mortality_points = _band_points(evidence.total_deaths, _MORTALITY_BANDS)
        if mortality_points:
            score += mortality_points
            signals.append(
                f"{evidence.total_deaths} deaths reported across {evidence.reporters_with_deaths} "
                f"different farms ({evidence.mortality_rate:.0%} of affected animals)."
            )
    elif evidence.total_deaths > 0:
        # Deliberately scored at zero, and said out loud: this is the
        # individual-vs-community line, and an official should be able to see
        # that the engine noticed the deaths and decided they were not yet
        # community evidence.
        signals.append(
            f"{evidence.total_deaths} deaths were reported, but all from one farm — counted as an "
            f"individual case, not community spread."
        )

    # 5. Deviation from this location's own baseline.
    baseline_points = _band_points(evidence.baseline_ratio, _BASELINE_BANDS)
    if baseline_points:
        score += baseline_points
        signals.append(
            f"Reporting is running at about {evidence.baseline_ratio:.1f}x this area's own recent "
            f"baseline."
        )
    elif evidence.baseline_weekly_rate > 0:
        signals.append(
            "Report volume is in line with this area's normal level for the season."
        )

    # 6. Persistence over separate days.
    persistence_points = _band_points(evidence.active_days, _PERSISTENCE_BANDS)
    if persistence_points:
        score += persistence_points
        signals.append(
            f"Reports arrived on {evidence.active_days} separate days rather than all at once."
        )

    # 7. Severity concentration, as a modifier rather than a driver.
    if evidence.severe_reporters >= MIN_INDEPENDENT_REPORTERS:
        score += _SEVERITY_CONCENTRATION_POINTS
        signals.append(
            f"{evidence.severe_reporters} of those farms were individually assessed as high or "
            f"urgent severity."
        )

    return min(100.0, round(score, 1)), signals


def _confidence_note(evidence: CommunityEvidence) -> Optional[str]:
    """A short caveat when the evidence base is thin.

    Where there is not enough history to judge what is normal for a location,
    the system says so rather than implying a confident outbreak call.
    """
    if evidence.baseline_weekly_rate <= 0:
        return (
            "This area has little prior reporting history, so there is no baseline to compare "
            "against — treat this as a provisional signal."
        )
    return None


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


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
    are fetched (the common case: a single new report just came in).

    `reporter_id` is selected because it is now the unit every community
    threshold is expressed in.
    """
    supabase = get_supabase_admin()
    cutoff = (now_utc() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    query = (
        supabase.table("health_reports")
        .select(
            "id,reporter_id,location_id,animal_type,affected_count,death_count,triage_level,created_at"
        )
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
        # Notify only on a genuinely NEW alert, never on a refresh of an
        # already-active one — otherwise every subsequent report at the same
        # location would re-notify every official for the same cluster.
        try:
            # Cached/batched lookup rather than another single-row query.
            district = geo_service.district_for_location(location_id)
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
            logger.warning(
                "Failed to notify officials of new alert at location %s", location_id, exc_info=True
            )

    # Link any newly-contributing reports (idempotent — skip ones already linked).
    linked = (
        supabase.table("alert_reports").select("report_id").eq("alert_id", alert["id"]).execute()
    )
    already_linked = {row["report_id"] for row in (linked.data or [])}
    new_links = [
        {"alert_id": alert["id"], "report_id": rid} for rid in report_ids if rid not in already_linked
    ]
    if new_links:
        supabase.table("alert_reports").insert(new_links).execute()

    return alert


def _location_label(location_id: str) -> str:
    """"Village, District, State" for an alert description.

    PERFORMANCE: this was its own single-row Supabase query, called once per
    detector — so a location that tripped all three detectors cost three
    identical lookups per detection run. geo_service.location_label reads
    from the shared, batched location cache instead.
    """
    return geo_service.location_label(location_id)


# ---------------------------------------------------------------------------
# Detectors
#
# Each decides only WHETHER its own pattern is present. The risk score and
# level come from the shared community assessment above, so all three speak
# the same language and none can invent a severity of its own.
# ---------------------------------------------------------------------------


def _detect_symptom_cluster(evidence: CommunityEvidence) -> Optional[Tuple[str, str, List[dict]]]:
    """Independent households describing the same symptom."""
    if evidence.reporters_sharing_top_symptom < MIN_SHARED_SYMPTOM_REPORTERS:
        return None
    contributing = [
        r for r in evidence.recent_reports if evidence.top_symptom in (r.get("symptom_codes") or [])
    ]
    if not contributing:
        return None
    description = (
        f"{evidence.reporters_sharing_top_symptom} separate farms in "
        f"{_location_label(evidence.location_id)} have independently reported "
        f"'{evidence.top_symptom}' in the last {CLUSTER_WINDOW_DAYS} days. Independent farms "
        f"describing the same sign can indicate a condition spreading in the area."
    )
    return "SYMPTOM_CLUSTER", description, contributing


def _detect_high_mortality(evidence: CommunityEvidence) -> Optional[Tuple[str, str, List[dict]]]:
    """Elevated deaths spanning more than one household.

    The two-household gate is the important part: a single farm losing
    animals is handled by individual triage and by the vet case workflow, and
    must not by itself put the village on an outbreak map.
    """
    if evidence.reporters_with_deaths < MIN_REPORTERS_WITH_DEATHS:
        return None
    meets_absolute = evidence.total_deaths >= HIGH_MORTALITY_MIN_DEATHS
    meets_rate = (
        evidence.total_affected >= HIGH_MORTALITY_MIN_AFFECTED_FOR_RATE
        and evidence.mortality_rate >= HIGH_MORTALITY_MIN_RATE
    )
    if not (meets_absolute or meets_rate):
        return None

    contributing = [r for r in evidence.recent_reports if (r.get("death_count") or 0) > 0]
    description = (
        f"{evidence.total_deaths} deaths have been reported from "
        f"{_location_label(evidence.location_id)} across {evidence.reporters_with_deaths} different "
        f"farms in the last {CLUSTER_WINDOW_DAYS} days — {evidence.mortality_rate:.0%} of the "
        f"{evidence.total_affected} affected animal(s). Deaths on multiple independent farms may "
        f"need investigation."
    )
    return "HIGH_MORTALITY", description, contributing


def _detect_unusual_increase(evidence: CommunityEvidence) -> Optional[Tuple[str, str, List[dict]]]:
    """This location reporting well above its own recent baseline.

    Requires independent households in the recent week too, so a single
    farmer filing a burst of reports cannot register as a community spike.
    """
    if evidence.recent_reporters_7d < INCREASE_MIN_RECENT_REPORTERS:
        return None

    if evidence.baseline_weekly_rate > 0:
        if evidence.baseline_ratio < INCREASE_RATIO_THRESHOLD:
            return None
        comparison = (
            f"about {evidence.baseline_ratio:.1f}x its recent baseline of "
            f"{evidence.baseline_weekly_rate:.1f} reports/week"
        )
    else:
        # No prior activity at all. The independent-reporter floor above is
        # itself the signal, and _confidence_note flags the missing baseline.
        comparison = "a location with no prior reporting history"

    contributing = evidence.recent_reports
    description = (
        f"{_location_label(evidence.location_id)} has seen reports from "
        f"{evidence.recent_reporters_7d} separate farms in the last {INCREASE_RECENT_DAYS} days — "
        f"{comparison}. A sudden rise in independent reporting can be an early outbreak signal."
    )
    return "UNUSUAL_INCREASE", description, contributing


_DETECTORS = (_detect_symptom_cluster, _detect_high_mortality, _detect_unusual_increase)


def assess_location(
    location_id: str, reports: List[dict]
) -> Tuple[CommunityEvidence, float, List[str]]:
    """Evidence, composite score and signals for one location.

    Exposed separately from run_detection so the scoring can be tested — and
    explained — without touching the database.
    """
    evidence = _build_evidence(location_id, reports)
    if not evidence.has_independent_corroboration:
        return evidence, 0.0, []
    score, signals = _score_evidence(evidence)
    note = _confidence_note(evidence)
    if note:
        signals.append(note)
    return evidence, score, signals


def run_detection(location_id: Optional[str] = None) -> List[dict]:
    """Run the community assessment. Pass a `location_id` to scope the scan to
    just that location (the normal, cheap path — called in the background
    right after a report is submitted there); omit it to re-scan every
    location with recent activity (the manual /official/alerts/recompute
    endpoint). Returns the alert rows that were created or refreshed."""
    by_location = _fetch_reports_by_location(location_id)
    # Resolve every location this run will describe in ONE query up front,
    # so the detectors' label/district lookups below are all cache hits.
    geo_service.get_location_rows(by_location.keys())

    touched: List[dict] = []
    for loc_id, loc_reports in by_location.items():
        evidence, score, signals = assess_location(loc_id, loc_reports)
        # THE separation rule: without independent corroboration there is no
        # community alert of any type, whatever the individual severity.
        if not evidence.has_independent_corroboration:
            continue

        risk_level = _score_to_level(score)
        for detector in _DETECTORS:
            result = detector(evidence)
            if result is None:
                continue
            alert_type, description, contributing = result
            touched.append(
                _upsert_alert(
                    loc_id, alert_type, risk_level, score, description, signals, contributing
                )
            )
    return touched
