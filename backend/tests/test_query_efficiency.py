"""
Stage 3 regression tests: the Official dashboard's data-retrieval cost.

These assert on the NUMBER OF SUPABASE ROUND TRIPS a request makes, not just
on the values it returns. Correctness was already covered by
test_surveillance_and_official.py; what was never guarded is the thing that
actually made the app feel slow — whole-table reads, a jurisdiction lookup
repeated on every endpoint, and the surveillance engine looking up the same
`locations` row once per detector.

`FakeSupabase.query_log` records every query issued, so a regression that
reintroduces an N+1 fails here instead of only showing up as a slow demo.
"""
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402
from app.services import (  # noqa: E402
    geo_service,
    notification_service,
    official_service,
    surveillance_engine,
)
from tests.fake_supabase import FakeSupabase  # noqa: E402

_PATCHED_MODULES = (
    geo_service,
    notification_service,
    official_service,
    surveillance_engine,
)


class _SupabaseBackedTest(unittest.TestCase):
    """Shared setup: one FakeSupabase shared by every service module."""

    def setUp(self):
        self.fake = FakeSupabase()
        for module in _PATCHED_MODULES:
            patcher = unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

    def seed_locations(self):
        self.fake.seed(
            "locations",
            [
                {"id": "loc-a", "village": "Alpha", "block": None, "district": "Nellore", "state": "AP"},
                {"id": "loc-b", "village": "Beta", "block": None, "district": "Nellore", "state": "AP"},
                {"id": "loc-x", "village": "Xi", "block": None, "district": "Guntur", "state": "AP"},
            ],
        )


class LocationLookupBatchingTests(_SupabaseBackedTest):
    def test_many_ids_resolve_in_one_query(self):
        self.seed_locations()
        self.fake.reset_query_log()

        rows = geo_service.get_location_rows(["loc-a", "loc-b", "loc-x"])

        self.assertEqual(set(rows), {"loc-a", "loc-b", "loc-x"})
        self.assertEqual(
            self.fake.queries_against("locations"),
            1,
            "three location ids must resolve in one batched query, not one query each",
        )

    def test_second_lookup_is_served_from_cache(self):
        self.seed_locations()
        geo_service.get_location_rows(["loc-a"])
        self.fake.reset_query_log()

        rows = geo_service.get_location_rows(["loc-a"])

        self.assertEqual(rows["loc-a"]["village"], "Alpha")
        self.assertEqual(
            self.fake.queries_against("locations"), 0, "a cached location must not be re-fetched"
        )

    def test_only_the_uncached_ids_are_fetched(self):
        self.seed_locations()
        geo_service.get_location_rows(["loc-a"])
        self.fake.reset_query_log()

        rows = geo_service.get_location_rows(["loc-a", "loc-b"])

        self.assertEqual(set(rows), {"loc-a", "loc-b"})
        self.assertEqual(self.fake.queries_against("locations"), 1)

    def test_location_label_reads_through_the_same_cache(self):
        self.seed_locations()
        geo_service.get_location_rows(["loc-a"])
        self.fake.reset_query_log()

        self.assertEqual(geo_service.location_label("loc-a"), "Alpha, Nellore, AP")
        self.assertEqual(self.fake.queries_against("locations"), 0)

    def test_unknown_location_label_degrades_gracefully(self):
        self.assertEqual(geo_service.location_label("does-not-exist"), "this area")

    def test_creating_a_location_invalidates_cached_jurisdictions(self):
        # An official's cached jurisdiction is a set of location ids; a new
        # location inside one of their districts makes that set incomplete.
        cache.cache_jurisdiction("official-1", {"loc-a"})
        self.assertTrue(cache.get_cached_jurisdiction("official-1")[0])

        cache.invalidate_jurisdictions()

        self.assertFalse(cache.get_cached_jurisdiction("official-1")[0])


class JurisdictionScopingTests(_SupabaseBackedTest):
    def setUp(self):
        super().setUp()
        self.seed_locations()
        self.fake.seed(
            "official_jurisdictions",
            [{"id": "j1", "official_id": "official-nellore", "district": "Nellore"}],
        )
        # `seed` inserts rows verbatim (unlike an insert() through the fake,
        # which fills defaults), so timestamps are explicit here.
        now = surveillance_engine.now_utc().isoformat()
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": "r-a",
                    "location_id": "loc-a",
                    "status": "UNDER_REVIEW",
                    "triage_level": "HIGH",
                    "animal_type": "CATTLE",
                    "affected_count": 2,
                    "death_count": 0,
                    "created_at": now,
                },
                {
                    "id": "r-x",
                    "location_id": "loc-x",
                    "status": "UNDER_REVIEW",
                    "triage_level": "URGENT",
                    "animal_type": "GOAT",
                    "affected_count": 4,
                    "death_count": 1,
                    "created_at": now,
                },
            ],
        )

    def test_scoped_official_sees_only_their_district(self):
        summary = official_service.get_dashboard_summary("official-nellore")
        # loc-x is in Guntur, outside this official's jurisdiction.
        self.assertEqual(summary.total_reports, 1)
        self.assertEqual(summary.high_urgent_reports, 1)

    def test_unscoped_official_still_sees_everything(self):
        # The pre-existing compatibility fallback: an official with no
        # configured jurisdiction is unscoped, not locked out.
        summary = official_service.get_dashboard_summary("official-with-no-jurisdiction")
        self.assertEqual(summary.total_reports, 2)

    def test_jurisdiction_is_resolved_once_then_cached(self):
        official_service.get_dashboard_summary("official-nellore")
        first_pass = self.fake.queries_against("official_jurisdictions")
        self.fake.reset_query_log()

        official_service.get_dashboard_summary("official-nellore")

        self.assertGreaterEqual(first_pass, 1)
        self.assertEqual(
            self.fake.queries_against("official_jurisdictions"),
            0,
            "the jurisdiction lookup must not repeat on every official endpoint",
        )

    def test_official_with_an_empty_jurisdiction_sees_nothing_not_everything(self):
        # A district that exists on paper but contains no locations must not
        # silently fall back to "show the whole country".
        self.fake.seed(
            "official_jurisdictions",
            [{"id": "j2", "official_id": "official-empty", "district": "Nowhere"}],
        )
        summary = official_service.get_dashboard_summary("official-empty")
        self.assertEqual(summary.total_reports, 0)


class SurveillanceLookupTests(_SupabaseBackedTest):
    def test_detection_run_does_not_refetch_the_same_location_per_detector(self):
        self.seed_locations()
        # Enough reports at one location to trip more than one detector, so
        # the old code path would have looked the location up repeatedly.
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": f"r{i}",
                    "location_id": "loc-a",
                    "animal_type": "CATTLE",
                    "affected_count": 3,
                    "death_count": 2,
                    "triage_level": "HIGH",
                    "created_at": surveillance_engine.now_utc().isoformat(),
                }
                for i in range(4)
            ],
        )
        self.fake.reset_query_log()

        surveillance_engine.run_detection(location_id="loc-a")

        self.assertLessEqual(
            self.fake.queries_against("locations"),
            1,
            "a detection run must resolve its locations once, not once per detector",
        )


if __name__ == "__main__":
    unittest.main()
