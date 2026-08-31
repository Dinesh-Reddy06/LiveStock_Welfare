"""
Service-layer tests for Community Disease Surveillance & Early Warning
(surveillance_engine.py) and the Official/Public Health dashboard
(official_service.py), exercised against the in-memory FakeSupabase client
(see fake_supabase.py) for the same reason as test_vet_case_management.py:
no network egress in this sandbox to install the real `supabase`/`fastapi`
packages. These import and run the actual production service functions —
detection thresholds, upsert/dedupe logic, dashboard aggregation, and the
PII-free contributing-report projection are all real code under test, not a
re-implementation of it.

All seeded timestamps are computed relative to *now* (never hardcoded dates)
so these tests keep passing regardless of when they're run — the engine
itself windows everything off `datetime.now(timezone.utc)`.
"""
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.health_report import HealthReportCreate  # noqa: E402
from app.services import geo_service, health_report_service, official_service, surveillance_engine  # noqa: E402
from app.services.official_service import OfficialError  # noqa: E402

# geo_service is included because official_service (Phase 6) now calls into
# it for jurisdiction-scoping — see the comment on the equivalent list in
# test_vet_case_management.py.
_MODULES_USING_SUPABASE_ADMIN = [health_report_service, official_service, surveillance_engine, geo_service]

LOC_A = "loc-a"  # symptom cluster
LOC_B = "loc-b"  # high mortality
LOC_C = "loc-c"  # unusual increase
LOC_D = "loc-d"  # duplicate-avoidance / dashboard
FARMER = "farmer-1"


def _iso(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def _seed_locations(fake: FakeSupabase):
    fake.seed(
        "locations",
        [
            {"id": LOC_A, "village": "Alpha", "block": "Alpha Block", "district": "Alpha Dt", "state": "AP"},
            {"id": LOC_B, "village": "Bravo", "block": "Bravo Block", "district": "Bravo Dt", "state": "AP"},
            {"id": LOC_C, "village": "Charlie", "block": "Charlie Block", "district": "Charlie Dt", "state": "AP"},
            {"id": LOC_D, "village": "Delta", "block": "Delta Block", "district": "Delta Dt", "state": "AP"},
        ],
    )
    fake.seed(
        "symptoms",
        [
            {"id": "s-fever", "code": "FEVER", "category": "GENERAL", "severity_weight": 3},
            {"id": "s-cough", "code": "COUGH", "category": "RESPIRATORY", "severity_weight": 2},
        ],
    )
    fake.seed(
        "profiles",
        [{"id": FARMER, "full_name": "Farmer One", "role": "FARMER", "preferred_language": "en",
          "location_id": LOC_A, "phone_number": "9999900000"}],
    )


def _seed_report(fake, report_id, location_id, days_ago, symptom_ids=(), death_count=0,
                  affected_count=5, triage_level="MEDIUM", animal_type="CATTLE"):
    fake.seed(
        "health_reports",
        [
            {
                "id": report_id,
                "reporter_id": FARMER,
                "animal_id": None,
                "herd_id": None,
                "location_id": location_id,
                "animal_type": animal_type,
                "affected_count": affected_count,
                "death_count": death_count,
                "condition_trend": "STABLE",
                "description": "test",
                "triage_level": triage_level,
                "risk_score": 25.0,
                "status": "NEW",
                "assigned_vet_id": None,
                "created_at": _iso(days_ago),
                "updated_at": _iso(days_ago),
            }
        ],
    )
    fake.seed(
        "report_symptoms",
        [{"id": f"rs-{report_id}-{sid}", "report_id": report_id, "symptom_id": sid} for sid in symptom_ids],
    )


class SurveillanceEngineTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        _seed_locations(self.fake)
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    # -- symptom cluster ---------------------------------------------------

    def test_symptom_cluster_detected_when_threshold_met(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        touched = surveillance_engine.run_detection(location_id=LOC_A)
        types = {a["alert_type"] for a in touched}
        self.assertIn("SYMPTOM_CLUSTER", types)
        alert = next(a for a in touched if a["alert_type"] == "SYMPTOM_CLUSTER")
        self.assertEqual(alert["report_count"], 3)
        self.assertIn("FEVER", alert["description"])

    def test_symptom_cluster_not_detected_below_threshold(self):
        for i in range(2):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        touched = surveillance_engine.run_detection(location_id=LOC_A)
        self.assertEqual(touched, [])

    def test_symptom_cluster_ignores_reports_outside_cluster_window(self):
        for i in range(3):
            _seed_report(self.fake, f"old{i}", LOC_A, days_ago=25, symptom_ids=["s-fever"])
        touched = surveillance_engine.run_detection(location_id=LOC_A)
        self.assertEqual(touched, [])

    # -- high mortality ------------------------------------------------------

    def test_high_mortality_detected_on_absolute_deaths(self):
        _seed_report(self.fake, "m1", LOC_B, days_ago=1, death_count=2, affected_count=10)
        _seed_report(self.fake, "m2", LOC_B, days_ago=2, death_count=2, affected_count=10)
        touched = surveillance_engine.run_detection(location_id=LOC_B)
        types = {a["alert_type"] for a in touched}
        self.assertIn("HIGH_MORTALITY", types)

    def test_high_mortality_not_detected_for_isolated_death(self):
        _seed_report(self.fake, "m1", LOC_B, days_ago=1, death_count=1, affected_count=20)
        touched = surveillance_engine.run_detection(location_id=LOC_B)
        self.assertEqual(touched, [])

    def test_high_mortality_rate_blocked_by_small_sample_size(self):
        # 1 death out of 1 affected animal is a 100% "rate", but a single
        # tiny report must not read as a community-level mortality alert —
        # this is the sample-size safeguard on the rate-based path.
        _seed_report(self.fake, "m1", LOC_B, days_ago=1, death_count=1, affected_count=1)
        touched = surveillance_engine.run_detection(location_id=LOC_B)
        self.assertEqual(touched, [])

    def test_high_mortality_rate_triggers_once_sample_is_large_enough(self):
        # Same ~33% mortality rate as a small-sample case, but with enough
        # affected animals (>= HIGH_MORTALITY_MIN_AFFECTED_FOR_RATE) that the
        # rate is meaningful — and still well under the absolute-deaths
        # threshold, so this is exercising the rate path specifically.
        _seed_report(self.fake, "m1", LOC_B, days_ago=1, death_count=1, affected_count=3)
        _seed_report(self.fake, "m2", LOC_B, days_ago=2, death_count=1, affected_count=3)
        touched = surveillance_engine.run_detection(location_id=LOC_B)
        types = {a["alert_type"] for a in touched}
        self.assertIn("HIGH_MORTALITY", types)
        alert = next(a for a in touched if a["alert_type"] == "HIGH_MORTALITY")
        self.assertIn("6 affected animal(s)", alert["signals"][0])

    # -- unusual increase ------------------------------------------------

    def test_unusual_increase_detected_with_no_baseline(self):
        for i in range(3):
            _seed_report(self.fake, f"i{i}", LOC_C, days_ago=1, symptom_ids=["s-cough"])
        touched = surveillance_engine.run_detection(location_id=LOC_C)
        types = {a["alert_type"] for a in touched}
        self.assertIn("UNUSUAL_INCREASE", types)

    def test_unusual_increase_not_triggered_below_floor(self):
        _seed_report(self.fake, "i0", LOC_C, days_ago=1)
        touched = surveillance_engine.run_detection(location_id=LOC_C)
        self.assertEqual(touched, [])

    # -- severity booster --------------------------------------------------

    def test_severe_triage_boosts_score_and_signals(self):
        for i in range(3):
            _seed_report(self.fake, f"sv{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"], triage_level="URGENT")
        touched = surveillance_engine.run_detection(location_id=LOC_A)
        alert = next(a for a in touched if a["alert_type"] == "SYMPTOM_CLUSTER")
        self.assertTrue(any("HIGH or URGENT" in s for s in alert["signals"]))
        self.assertGreaterEqual(alert["risk_score"], 70)  # boosted into HIGH

    # -- duplicate avoidance -------------------------------------------------

    def test_rerunning_detection_upserts_instead_of_duplicating(self):
        for i in range(3):
            _seed_report(self.fake, f"d{i}", LOC_D, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_D)
        surveillance_engine.run_detection(location_id=LOC_D)
        cluster_alerts = [
            a for a in self.fake.tables["alerts"] if a["location_id"] == LOC_D and a["alert_type"] == "SYMPTOM_CLUSTER"
        ]
        self.assertEqual(len(cluster_alerts), 1)

    def test_resolved_alert_does_not_block_new_detection(self):
        # Isolate a single alert_type (SYMPTOM_CLUSTER) so this test isn't
        # coupled to whether UNUSUAL_INCREASE also happens to fire on the
        # same seeded reports — both detectors legitimately can, and do,
        # fire off the same underlying data; that's expected, not a bug.
        for i in range(3):
            _seed_report(self.fake, f"r{i}", LOC_D, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_D)
        cluster_alert = next(
            a for a in self.fake.tables["alerts"] if a["location_id"] == LOC_D and a["alert_type"] == "SYMPTOM_CLUSTER"
        )
        cluster_alert["status"] = "RESOLVED"
        for i in range(3):
            _seed_report(self.fake, f"r2-{i}", LOC_D, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_D)
        cluster_alerts = [
            a for a in self.fake.tables["alerts"] if a["location_id"] == LOC_D and a["alert_type"] == "SYMPTOM_CLUSTER"
        ]
        self.assertEqual(len(cluster_alerts), 2)  # the resolved one, plus a fresh ACTIVE one
        self.assertEqual(sum(1 for a in cluster_alerts if a["status"] == "ACTIVE"), 1)

    def test_run_detection_scoped_to_one_location_does_not_touch_others(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        for i in range(3):
            _seed_report(self.fake, f"i{i}", LOC_C, days_ago=1, symptom_ids=["s-cough"])
        touched = surveillance_engine.run_detection(location_id=LOC_A)
        self.assertTrue(all(a["location_id"] == LOC_A for a in touched))

    # -- integration: submitting a real report triggers detection -----------

    def test_submitting_health_report_triggers_detection_for_its_location(self):
        for i in range(2):
            _seed_report(self.fake, f"pre{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        # Same exact address text as LOC_A -- get_or_create_location resolves
        # back to that same row (this is what lets the surveillance engine
        # detect a cluster across independently-submitted reports; see
        # geo_service.get_or_create_location's module note).
        payload = HealthReportCreate(
            animal_id=None,
            herd_id=None,
            address={"village": "Alpha", "block": "Alpha Block", "district": "Alpha Dt", "state": "AP"},
            animal_type="CATTLE",
            affected_count=4,
            death_count=0,
            symptoms_started_at=None,
            condition_trend="STABLE",
            description="third report, should complete the cluster",
            symptom_ids=["s-fever"],
        )
        health_report_service.submit_health_report(FARMER, payload)
        cluster_alerts = [
            a for a in self.fake.tables["alerts"] if a["location_id"] == LOC_A and a["alert_type"] == "SYMPTOM_CLUSTER"
        ]
        self.assertEqual(len(cluster_alerts), 1)
        self.assertEqual(cluster_alerts[0]["report_count"], 3)

    def test_submit_health_report_still_succeeds_if_detection_raises(self):
        # Best-effort guarantee: a broken surveillance engine must never
        # block a farmer's report from being saved.
        payload = HealthReportCreate(
            animal_id=None, herd_id=None,
            address={"village": "Alpha", "block": "Alpha Block", "district": "Alpha Dt", "state": "AP"},
            animal_type="CATTLE",
            affected_count=1, death_count=0, symptoms_started_at=None,
            condition_trend="STABLE", description="d", symptom_ids=["s-fever"],
        )
        with unittest.mock.patch.object(
            surveillance_engine, "run_detection", side_effect=RuntimeError("boom")
        ):
            response = health_report_service.submit_health_report(FARMER, payload)
        self.assertIsNotNone(response.id)


OFFICIAL = "official-1"  # unscoped throughout this class -- no jurisdiction rows seeded


class OfficialServiceTestCase(unittest.TestCase):
    """Unscoped throughout (OFFICIAL has zero official_jurisdictions rows in
    every test here) -- this doubles as coverage of the Phase 6
    compatibility fallback: an official with no configured jurisdiction
    keeps seeing everything, exactly like before that phase shipped. Actual
    jurisdiction *scoping/enforcement* is covered separately in
    test_geo_routing.py."""

    def setUp(self):
        self.fake = FakeSupabase()
        _seed_locations(self.fake)
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def test_dashboard_summary_counts(self):
        _seed_report(self.fake, "d1", LOC_D, days_ago=1, triage_level="URGENT")
        _seed_report(self.fake, "d2", LOC_D, days_ago=1, triage_level="LOW")
        self.fake.tables["health_reports"][1]["status"] = "UNDER_REVIEW"
        summary = official_service.get_dashboard_summary(OFFICIAL)
        self.assertEqual(summary.total_reports, 2)
        self.assertEqual(summary.recent_reports_7d, 2)
        self.assertEqual(summary.active_cases, 1)
        self.assertEqual(summary.high_urgent_reports, 1)

    def test_dashboard_recent_alerts_are_pii_free_and_sorted_by_severity(self):
        for i in range(3):
            _seed_report(self.fake, f"m{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        for i in range(3):
            _seed_report(self.fake, f"n{i}", LOC_B, days_ago=1, death_count=2, affected_count=5)
        surveillance_engine.run_detection(location_id=LOC_A)
        surveillance_engine.run_detection(location_id=LOC_B)
        summary = official_service.get_dashboard_summary(OFFICIAL)
        self.assertGreaterEqual(len(summary.recent_alerts), 1)
        for item in summary.recent_alerts:
            self.assertFalse(hasattr(item, "reporter"))
            self.assertFalse(hasattr(item, "phone_number"))

    def test_list_alerts_filters_by_status(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_A)
        active = official_service.list_alerts(OFFICIAL, status="ACTIVE")
        resolved = official_service.list_alerts(OFFICIAL, status="RESOLVED")
        self.assertGreaterEqual(len(active), 1)
        self.assertTrue(all(a.status == "ACTIVE" for a in active))
        self.assertEqual(len(resolved), 0)

    def test_alert_detail_has_no_reporter_identity_fields(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_A)
        alert_id = self.fake.tables["alerts"][0]["id"]
        detail = official_service.get_alert_detail(OFFICIAL, alert_id)
        self.assertEqual(len(detail.contributing_reports), 3)
        for r in detail.contributing_reports:
            self.assertFalse(hasattr(r, "reporter_id"))
            self.assertFalse(hasattr(r, "full_name"))
            self.assertFalse(hasattr(r, "phone_number"))
        self.assertTrue(len(detail.signals) >= 1)

    def test_get_alert_detail_not_found(self):
        with self.assertRaises(OfficialError) as ctx:
            official_service.get_alert_detail(OFFICIAL, "nonexistent")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_update_alert_status_success(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_A)
        alert_id = self.fake.tables["alerts"][0]["id"]
        detail = official_service.update_alert_status(OFFICIAL, alert_id, "INVESTIGATING")
        self.assertEqual(detail.status, "INVESTIGATING")

    def test_update_alert_status_rejects_invalid_value(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        surveillance_engine.run_detection(location_id=LOC_A)
        alert_id = self.fake.tables["alerts"][0]["id"]
        with self.assertRaises(OfficialError) as ctx:
            official_service.update_alert_status(OFFICIAL, alert_id, "BOGUS")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_update_alert_status_not_found(self):
        with self.assertRaises(OfficialError) as ctx:
            official_service.update_alert_status(OFFICIAL, "nonexistent", "RESOLVED")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_recompute_all_alerts_scans_every_location(self):
        for i in range(3):
            _seed_report(self.fake, f"c{i}", LOC_A, days_ago=1, symptom_ids=["s-fever"])
        for i in range(3):
            _seed_report(self.fake, f"n{i}", LOC_B, days_ago=1, death_count=2, affected_count=5)
        items = official_service.recompute_all_alerts(OFFICIAL)
        locations_touched = {item.location.id for item in items if item.location}
        self.assertIn(LOC_A, locations_touched)
        self.assertIn(LOC_B, locations_touched)

    def test_trends_aggregation(self):
        _seed_report(self.fake, "t1", LOC_A, days_ago=1, symptom_ids=["s-fever"], triage_level="HIGH",
                     animal_type="CATTLE")
        _seed_report(self.fake, "t2", LOC_A, days_ago=2, symptom_ids=["s-fever", "s-cough"], triage_level="LOW",
                     animal_type="GOAT")
        trends = official_service.get_trends(OFFICIAL)
        self.assertEqual(sum(d.count for d in trends.reports_over_time), 2)
        # The series is zero-filled across the whole window (not just days
        # that had a report) so the Trends chart reads as a real day-by-day
        # trend instead of a couple of wide, near-solid bars.
        self.assertEqual(len(trends.reports_over_time), trends.window_days + 1)
        dates = [d.date for d in trends.reports_over_time]
        self.assertEqual(dates, sorted(dates))  # strictly chronological, no gaps
        non_zero_days = [d for d in trends.reports_over_time if d.count > 0]
        self.assertEqual(len(non_zero_days), 2)
        severity_map = {s.level: s.count for s in trends.severity_distribution}
        self.assertEqual(severity_map.get("HIGH"), 1)
        self.assertEqual(severity_map.get("LOW"), 1)
        symptom_map = {s.code: s.count for s in trends.top_symptoms}
        self.assertEqual(symptom_map.get("FEVER"), 2)
        self.assertEqual(symptom_map.get("COUGH"), 1)
        animal_map = {a.animal_type: a.count for a in trends.animal_type_distribution}
        self.assertEqual(animal_map.get("CATTLE"), 1)
        self.assertEqual(animal_map.get("GOAT"), 1)
        loc_map = {lc.location.id: lc.report_count for lc in trends.location_distribution}
        self.assertEqual(loc_map.get(LOC_A), 2)

    def test_trends_reports_over_time_zero_filled_with_no_reports(self):
        trends = official_service.get_trends(OFFICIAL)
        self.assertEqual(len(trends.reports_over_time), trends.window_days + 1)
        self.assertTrue(all(d.count == 0 for d in trends.reports_over_time))


if __name__ == "__main__":
    unittest.main()
