"""
Service-layer tests for the Bug Fix: Saved Location Options.

Covers the two things the bug report is actually about:
  1. `reference_service.list_locations()` must reflect whatever is really in
     the `locations` table right now — dynamically, with no hardcoded rows —
     whether that is many locations, exactly one (today's real production
     state), or none yet.
  2. `profile_service.update_profile()` must correctly persist a chosen
     `location_id` on the caller's own profile row, and that change must
     never touch any existing `health_reports` row's own `location_id` (the
     "important separation" the bug report calls out: a profile's saved
     location is only a default, never a rewrite of report history).

Exercised against the in-memory FakeSupabase client, for the same reason as
every other service-layer test in this directory: the real `supabase`/
`fastapi` packages cannot be installed in this sandbox (no network egress).
"""
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.profile import ProfileUpdate  # noqa: E402
from app.services import profile_service, reference_service  # noqa: E402

_MODULES_USING_SUPABASE_ADMIN = [profile_service, reference_service]


class ListLocationsTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def test_returns_every_seeded_location_not_a_hardcoded_list(self):
        self.fake.seed(
            "locations",
            [
                {"id": "loc-1", "village": "Kandukur", "block": "Kandukur Block",
                 "district": "Nellore", "state": "Andhra Pradesh"},
                {"id": "loc-2", "village": "Anantapur", "block": None,
                 "district": "Anantapur", "state": "Andhra Pradesh"},
                {"id": "loc-3", "village": "Warangal", "block": "Hanamkonda",
                 "district": "Warangal", "state": "Telangana"},
            ],
        )
        result = reference_service.list_locations()
        self.assertEqual({loc.id for loc in result}, {"loc-1", "loc-2", "loc-3"})
        # `block` is optional and must survive a null value untouched.
        by_id = {loc.id: loc for loc in result}
        self.assertIsNone(by_id["loc-2"].block)

    def test_reflects_exactly_one_real_location_when_thats_all_that_exists(self):
        # Matches today's actual production data: do not invent extra
        # locations just because the UI would look nicer with more options.
        self.fake.seed(
            "locations",
            [{"id": "loc-1", "village": "Kandukur", "block": "Kandukur Block",
              "district": "Nellore", "state": "Andhra Pradesh"}],
        )
        result = reference_service.list_locations()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].village, "Kandukur")

    def test_returns_empty_list_rather_than_erroring_when_none_exist_yet(self):
        result = reference_service.list_locations()
        self.assertEqual(result, [])

    def test_newly_inserted_location_appears_without_any_code_change(self):
        self.fake.seed(
            "locations",
            [{"id": "loc-1", "village": "Kandukur", "block": "Kandukur Block",
              "district": "Nellore", "state": "Andhra Pradesh"}],
        )
        self.assertEqual(len(reference_service.list_locations()), 1)

        # Simulate someone inserting a new row directly into the DB later —
        # the same service call must pick it up automatically.
        self.fake.tables["locations"].append(
            {"id": "loc-2", "village": "Ongole", "block": None, "district": "Prakasam", "state": "Andhra Pradesh"}
        )
        result = reference_service.list_locations()
        self.assertEqual({loc.id for loc in result}, {"loc-1", "loc-2"})


class ProfileLocationPersistenceTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

        self.fake.seed(
            "locations",
            [
                {"id": "loc-1", "village": "Kandukur", "block": "Kandukur Block",
                 "district": "Nellore", "state": "Andhra Pradesh"},
                {"id": "loc-2", "village": "Ongole", "block": None, "district": "Prakasam", "state": "Andhra Pradesh"},
            ],
        )
        self.fake.seed(
            "profiles",
            [{"id": "farmer-1", "full_name": "Asha Devi", "role": "FARMER",
              "preferred_language": "en", "location_id": "loc-1", "phone_number": None}],
        )

    def test_updating_location_id_persists_on_the_profile_row(self):
        updated = profile_service.update_profile(
            "farmer-1",
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", location_id="loc-2", phone_number=None),
        )
        self.assertEqual(updated.location_id, "loc-2")

        # Simulates "after refresh or re-login" — a fresh read of the row,
        # not the value handed back by the update call itself.
        refetched = profile_service.get_profile("farmer-1")
        self.assertEqual(refetched.location_id, "loc-2")

    def test_clearing_location_id_persists_as_not_set(self):
        profile_service.update_profile(
            "farmer-1",
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", location_id=None, phone_number=None),
        )
        refetched = profile_service.get_profile("farmer-1")
        self.assertIsNone(refetched.location_id)

    def test_changing_profile_location_never_touches_existing_report_locations(self):
        # A report filed while the farmer's saved location was loc-1.
        self.fake.seed(
            "health_reports",
            [{"id": "r1", "reporter_id": "farmer-1", "location_id": "loc-1", "animal_type": "CATTLE",
              "affected_count": 1, "death_count": 0, "triage_level": "LOW", "risk_score": 1,
              "condition_trend": "UNKNOWN", "description": None, "animal_id": None, "herd_id": None}],
        )

        profile_service.update_profile(
            "farmer-1",
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", location_id="loc-2", phone_number=None),
        )

        report_row = next(r for r in self.fake.tables["health_reports"] if r["id"] == "r1")
        self.assertEqual(report_row["location_id"], "loc-1")


if __name__ == "__main__":
    unittest.main()
