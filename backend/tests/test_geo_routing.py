"""
Service-layer tests for Phase 6: Smart Geographic Routing & Jurisdiction
Management (geo_service.py, plus the district-scoping added to
vet_case_service.list_cases and every official_service function),
exercised against the in-memory FakeSupabase client for the same reasons
as the other service-layer test files in this directory.

Compatibility/fallback coverage (an unconfigured vet/official sees
everything, exactly like before this phase) already lives in
test_vet_case_management.py and test_surveillance_and_official.py, since
neither of those seeds any vet_service_areas/official_jurisdictions rows —
that's the natural, most convincing proof the fallback works, rather than
re-testing it in isolation here. This file focuses on what's new: actual
district scoping and enforcement.
"""
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.services import geo_service, official_service, profile_service, surveillance_engine, vet_case_service  # noqa: E402
from app.services.geo_service import GeoError  # noqa: E402
from app.services.official_service import OfficialError  # noqa: E402

# profile_service is needed too -- vet_case_service._to_list_item looks up
# the reporter's profile for every case row.
_MODULES_USING_SUPABASE_ADMIN = [geo_service, official_service, profile_service, surveillance_engine, vet_case_service]

DISTRICT_A = "Alpha Dt"
DISTRICT_B = "Bravo Dt"
DISTRICT_C = "Charlie Dt"  # deliberately never assigned to any vet -> orphan

LOC_A = "loc-a"  # in DISTRICT_A
LOC_B = "loc-b"  # in DISTRICT_B
LOC_C = "loc-c"  # in DISTRICT_C (orphan district)

FARMER = "farmer-1"
VET_SCOPED = "vet-scoped"  # covers DISTRICT_A only
VET_OTHER = "vet-other"  # covers DISTRICT_B only
OFFICIAL_SCOPED = "official-scoped"  # jurisdiction: DISTRICT_A only


def _iso(days_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


def _seed_common(fake: FakeSupabase):
    fake.seed(
        "locations",
        [
            {"id": LOC_A, "village": "Alpha Village", "block": "Alpha Block", "district": DISTRICT_A, "state": "AP"},
            {"id": LOC_B, "village": "Bravo Village", "block": "Bravo Block", "district": DISTRICT_B, "state": "AP"},
            {"id": LOC_C, "village": "Charlie Village", "block": "Charlie Block", "district": DISTRICT_C, "state": "AP"},
        ],
    )
    fake.seed(
        "profiles",
        [
            {"id": FARMER, "full_name": "Farmer One", "role": "FARMER", "preferred_language": "en",
             "location_id": LOC_A, "phone_number": "9999900000"},
            {"id": VET_SCOPED, "full_name": "Dr. Scoped", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": VET_OTHER, "full_name": "Dr. Other", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": OFFICIAL_SCOPED, "full_name": "Official Scoped", "role": "OFFICIAL", "preferred_language": "en",
             "location_id": None, "phone_number": None},
        ],
    )


def _seed_case(
    fake: FakeSupabase,
    report_id: str,
    location_id: str,
    status: str = "UNDER_REVIEW",
    reporter_id: str = FARMER,
):
    """Seed one health report.

    `reporter_id` matters for anything that runs the community surveillance
    engine: it counts independent households, so a fixture that wants an
    alert must vary this (see surveillance_engine.py).
    """
    fake.seed(
        "health_reports",
        [
            {
                "id": report_id,
                "reporter_id": reporter_id,
                "animal_id": None,
                "herd_id": None,
                "location_id": location_id,
                "animal_type": "CATTLE",
                "affected_count": 2,
                "death_count": 0,
                "condition_trend": "STABLE",
                "description": "test",
                "triage_level": "MEDIUM",
                "risk_score": 25.0,
                "status": status,
                "assigned_vet_id": None,
                "created_at": _iso(1),
                "updated_at": _iso(1),
            }
        ],
    )


class _GeoTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        _seed_common(self.fake)
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])


class GeoServiceTestCase(_GeoTestCase):
    def test_list_districts_is_sorted_and_deduped(self):
        self.assertEqual(geo_service.list_districts(), sorted({DISTRICT_A, DISTRICT_B, DISTRICT_C}))

    def test_set_and_get_vet_districts_round_trip(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A, DISTRICT_A, " " + DISTRICT_B + " "])
        self.assertEqual(geo_service.get_vet_districts(VET_SCOPED), sorted([DISTRICT_A, DISTRICT_B]))

    def test_set_vet_districts_rejects_unknown_district(self):
        with self.assertRaises(GeoError) as ctx:
            geo_service.set_vet_districts(VET_SCOPED, ["Nowhere Dt"])
        self.assertEqual(ctx.exception.status_code, 422)

    def test_set_vet_districts_is_replace_all(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A, DISTRICT_B])
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_C])
        self.assertEqual(geo_service.get_vet_districts(VET_SCOPED), [DISTRICT_C])

    def test_set_vet_districts_empty_list_clears_to_unscoped(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        geo_service.set_vet_districts(VET_SCOPED, [])
        self.assertEqual(geo_service.get_vet_districts(VET_SCOPED), [])

    def test_official_districts_independent_of_vet_districts(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_B])
        self.assertEqual(geo_service.get_vet_districts(VET_SCOPED), [DISTRICT_A])
        self.assertEqual(geo_service.get_official_districts(OFFICIAL_SCOPED), [DISTRICT_B])

    def test_districts_covered_by_any_vet(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        geo_service.set_vet_districts(VET_OTHER, [DISTRICT_B])
        self.assertEqual(geo_service.districts_covered_by_any_vet(), {DISTRICT_A, DISTRICT_B})
        self.assertNotIn(DISTRICT_C, geo_service.districts_covered_by_any_vet())


class VetDistrictRoutingTestCase(_GeoTestCase):
    def test_scoped_vet_sees_case_inside_their_district(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        _seed_case(self.fake, "r1", LOC_A)
        items = vet_case_service.list_cases(VET_SCOPED)
        self.assertIn("r1", {i.id for i in items})

    def test_scoped_vet_does_not_see_case_outside_their_district(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        geo_service.set_vet_districts(VET_OTHER, [DISTRICT_B])  # DISTRICT_B is covered, just not by VET_SCOPED
        _seed_case(self.fake, "r1", LOC_B)
        items = vet_case_service.list_cases(VET_SCOPED)
        self.assertNotIn("r1", {i.id for i in items})

    def test_no_local_vet_fallback_keeps_orphan_district_case_visible(self):
        # DISTRICT_C has no vet covering it at all -- a scoped vet who
        # doesn't cover it must still see the case rather than it being
        # silently hidden from everyone.
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        _seed_case(self.fake, "r1", LOC_C)
        items = vet_case_service.list_cases(VET_SCOPED)
        self.assertIn("r1", {i.id for i in items})

    def test_fallback_case_is_visible_to_every_vet_not_just_one(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        geo_service.set_vet_districts(VET_OTHER, [DISTRICT_B])
        _seed_case(self.fake, "r1", LOC_C)
        self.assertIn("r1", {i.id for i in vet_case_service.list_cases(VET_SCOPED)})
        self.assertIn("r1", {i.id for i in vet_case_service.list_cases(VET_OTHER)})

    def test_claimed_case_stays_visible_to_owner_regardless_of_district(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        _seed_case(self.fake, "r1", LOC_B, status="INVESTIGATING")
        self.fake.tables["health_reports"][0]["assigned_vet_id"] = VET_SCOPED
        items = vet_case_service.list_cases(VET_SCOPED)
        self.assertIn("r1", {i.id for i in items})

    def test_legacy_vet_with_rows_in_two_districts_treats_the_first_as_primary(self):
        # PHASE 1 (item 7): a vet now registers exactly ONE primary district
        # at signup -- there is no longer any API path that gives a vet
        # `vet_service_areas` rows in two different districts. This can
        # still happen at the data layer (e.g. a pre-Phase-1 account, or
        # direct test seeding via the legacy set_vet_districts helper used
        # throughout this file), so this documents the resulting, now
        # intentional behaviour: geo_service.get_primary_district treats
        # only the first (alphabetically) district as authoritative --
        # cases in that district are visible, cases in the second district
        # are now excluded (per item 8, "outside district: exclude") since
        # that district IS covered, by this very account, just not as its
        # registered primary.
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A, DISTRICT_B])
        self.assertEqual(geo_service.get_primary_district("VETERINARIAN", VET_SCOPED), DISTRICT_A)
        _seed_case(self.fake, "r1", LOC_A)
        _seed_case(self.fake, "r2", LOC_B)
        ids = {i.id for i in vet_case_service.list_cases(VET_SCOPED)}
        self.assertIn("r1", ids)
        self.assertNotIn("r2", ids)


class OfficialJurisdictionTestCase(_GeoTestCase):
    def _make_alert(self, location_id: str, alert_id: str) -> dict:
        row = {
            "id": alert_id,
            "location_id": location_id,
            "alert_type": "SYMPTOM_CLUSTER",
            "risk_level": "MEDIUM",
            "risk_score": 50.0,
            "status": "ACTIVE",
            "description": "test alert",
            "signals": ["test"],
            "report_count": 3,
            "window_start": _iso(5),
            "window_end": _iso(0),
            "created_at": _iso(0),
            "updated_at": _iso(0),
        }
        self.fake.seed("alerts", [row])
        return row

    def test_scoped_official_dashboard_counts_only_their_district(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        _seed_case(self.fake, "r1", LOC_A, status="NEW")
        _seed_case(self.fake, "r2", LOC_B, status="NEW")
        summary = official_service.get_dashboard_summary(OFFICIAL_SCOPED)
        self.assertEqual(summary.total_reports, 1)

    def test_scoped_official_list_alerts_excludes_other_district(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        self._make_alert(LOC_A, "a1")
        self._make_alert(LOC_B, "a2")
        alerts = official_service.list_alerts(OFFICIAL_SCOPED)
        ids = {a.id for a in alerts}
        self.assertIn("a1", ids)
        self.assertNotIn("a2", ids)

    def test_scoped_official_cannot_get_alert_detail_outside_jurisdiction(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        self._make_alert(LOC_B, "a2")
        with self.assertRaises(OfficialError) as ctx:
            official_service.get_alert_detail(OFFICIAL_SCOPED, "a2")
        self.assertEqual(ctx.exception.status_code, 404)  # not 403 -- don't reveal it exists

    def test_scoped_official_can_get_alert_detail_inside_jurisdiction(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        self._make_alert(LOC_A, "a1")
        detail = official_service.get_alert_detail(OFFICIAL_SCOPED, "a1")
        self.assertEqual(detail.id, "a1")

    def test_scoped_official_cannot_update_alert_status_outside_jurisdiction(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        self._make_alert(LOC_B, "a2")
        with self.assertRaises(OfficialError) as ctx:
            official_service.update_alert_status(OFFICIAL_SCOPED, "a2", "RESOLVED")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_scoped_official_trends_excludes_other_district(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        _seed_case(self.fake, "r1", LOC_A, status="NEW")
        _seed_case(self.fake, "r2", LOC_B, status="NEW")
        trends = official_service.get_trends(OFFICIAL_SCOPED)
        self.assertEqual(sum(d.count for d in trends.reports_over_time), 1)
        loc_ids = {lc.location.id for lc in trends.location_distribution}
        self.assertIn(LOC_A, loc_ids)
        self.assertNotIn(LOC_B, loc_ids)

    def test_recompute_scans_globally_but_returns_only_jurisdiction_alerts(self):
        # Seed enough reports in BOTH districts to trigger real detection,
        # so this also proves the underlying scan wasn't narrowed -- only
        # the returned list is.
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        # Distinct households at each location: community detection requires
        # independent sources, so same-farmer fixtures raise nothing.
        for i in range(3):
            _seed_case(self.fake, f"a{i}", LOC_A, reporter_id=f"farmer-a{i}")
            self.fake.tables["health_reports"][-1]["death_count"] = 2
            self.fake.tables["health_reports"][-1]["affected_count"] = 5
        for i in range(3):
            _seed_case(self.fake, f"b{i}", LOC_B, reporter_id=f"farmer-b{i}")
            self.fake.tables["health_reports"][-1]["death_count"] = 2
            self.fake.tables["health_reports"][-1]["affected_count"] = 5

        items = official_service.recompute_all_alerts(OFFICIAL_SCOPED)
        returned_locations = {item.location.id for item in items if item.location}
        self.assertIn(LOC_A, returned_locations)
        self.assertNotIn(LOC_B, returned_locations)

        # The scan itself was global: an unscoped official sees both.
        all_alert_locations = {a["location_id"] for a in self.fake.tables.get("alerts", [])}
        self.assertIn(LOC_A, all_alert_locations)
        self.assertIn(LOC_B, all_alert_locations)


if __name__ == "__main__":
    unittest.main()
