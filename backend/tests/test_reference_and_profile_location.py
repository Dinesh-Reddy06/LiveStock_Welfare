"""
Service-layer tests for the address/location model.

Covers:
  1. `reference_service.list_locations()` must reflect whatever is really in
     the `locations` table right now — dynamically, with no hardcoded rows.
     (This function is no longer used to populate any user-facing dropdown —
     see FINAL BUG-FIX pass req #2/#19 — but it's kept as a thin, honest
     reference-data read and is still covered here.)
  2. `profile_service.create_profile()` must correctly persist a caller's own
     free-text address on their profile row (their OWN dedicated `locations`
     row, reusing an existing exact-match row rather than duplicating one --
     the same get-or-create behaviour used for animals/herds/reports).
  3. PHASE 1 (item 3, "prototype location rule"): that registered address is
     captured exactly ONCE at signup and is DISPLAY-ONLY from then on --
     `ProfileUpdate` has no address field at all any more (see its
     docstring), so `profile_service.update_profile()` can never change a
     caller's registered address, and (unchanged from before Phase 1) never
     touches any existing `health_reports` row's own `location_id`
     (Requirements Lock V2 section 3: a profile's saved address is only a
     default, never a rewrite of report history) — nor any other farmer's
     profile/animal/herd address.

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

from app.models.profile import ProfileCreate, ProfileUpdate  # noqa: E402
from app.services import geo_service, profile_service, reference_service  # noqa: E402

_MODULES_USING_SUPABASE_ADMIN = [geo_service, profile_service, reference_service]

_ADDRESS_A = {"village": "Kandukur", "block": "Kandukur Block", "district": "Nellore", "state": "Andhra Pradesh"}
_ADDRESS_B = {"village": "Ongole", "district": "Prakasam", "state": "Andhra Pradesh"}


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

    def test_returns_empty_list_rather_than_erroring_when_none_exist_yet(self):
        result = reference_service.list_locations()
        self.assertEqual(result, [])


class ProfileAddressPersistenceTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

        self.fake.seed("locations", [{"id": "loc-1", **_ADDRESS_A}])
        self.fake.seed(
            "profiles",
            [{"id": "farmer-1", "full_name": "Asha Devi", "role": "FARMER",
              "preferred_language": "en", "location_id": "loc-1", "phone_number": "9876543210"}],
        )

    def test_registering_address_at_signup_persists_on_the_profile_row(self):
        # PHASE 1: a registered address is now set via ProfileCreate (see
        # test_new_profile_gets_its_own_dedicated_location_row below for the
        # get-or-create/dedup behaviour) -- this checks that it reads back
        # correctly, including "after refresh or re-login" (a fresh
        # `get_profile` read, not a value cached from the create call).
        refetched = profile_service.get_profile("farmer-1")
        self.assertEqual(refetched.address.village, "Kandukur")
        self.assertEqual(refetched.address.district, "Nellore")

    def test_updating_profile_never_changes_the_registered_address(self):
        # PHASE 1 (item 3, "prototype location rule"): ProfileUpdate has no
        # address field at all any more -- there is no payload shape that
        # could change a caller's registered address after signup. Even a
        # full name/phone/language update must leave it exactly as
        # registered.
        profile_service.update_profile(
            "farmer-1",
            ProfileUpdate(full_name="Asha Devi M.", preferred_language="hi", phone_number="9876543210"),
        )
        refetched = profile_service.get_profile("farmer-1")
        self.assertEqual(refetched.address.village, "Kandukur")
        self.assertEqual(refetched.address.district, "Nellore")
        self.assertEqual(refetched.location_id, "loc-1")

        # The registered location row itself is untouched too.
        loc_1_row = next(l for l in self.fake.tables["locations"] if l["id"] == "loc-1")
        self.assertEqual(loc_1_row["village"], "Kandukur")
        self.assertEqual(loc_1_row["district"], "Nellore")

    def test_updating_profile_never_touches_existing_report_locations(self):
        # A report filed against its OWN, separate location row (a real
        # report never shares a location_id with a profile — see
        # health_report_service.submit_health_report, which always creates a
        # fresh row for the incident address). Unchanged from before Phase 1
        # (Requirements Lock V2 section 3), just no longer exercised via an
        # address update, since that payload shape no longer exists.
        self.fake.seed("locations", [{"id": "loc-report", **_ADDRESS_A}])
        self.fake.seed(
            "health_reports",
            [{"id": "r1", "reporter_id": "farmer-1", "location_id": "loc-report", "animal_type": "CATTLE",
              "affected_count": 1, "death_count": 0, "triage_level": "LOW", "risk_score": 1,
              "condition_trend": "UNKNOWN", "description": None, "animal_id": None, "herd_id": None}],
        )

        profile_service.update_profile(
            "farmer-1",
            ProfileUpdate(full_name="Asha Devi", preferred_language="en", phone_number="9876543210"),
        )

        # The report's own location_id (and the row it points at) are
        # completely unaffected by the profile update.
        report_row = next(r for r in self.fake.tables["health_reports"] if r["id"] == "r1")
        self.assertEqual(report_row["location_id"], "loc-report")
        report_location_row = next(l for l in self.fake.tables["locations"] if l["id"] == "loc-report")
        self.assertEqual(report_location_row["village"], "Kandukur")

    def test_new_profile_gets_its_own_dedicated_location_row(self):
        created = profile_service.create_profile(
            "farmer-2",
            ProfileCreate(full_name="Ravi Kumar", role="FARMER", phone_number="9876500000", address=_ADDRESS_B),
        )
        self.assertNotEqual(created.location_id, "loc-1")
        self.assertEqual(created.address.village, "Ongole")
        # farmer-1's own row is unaffected.
        self.assertEqual(profile_service.get_profile("farmer-1").location_id, "loc-1")

    def test_registering_an_address_matching_an_existing_row_reuses_it(self):
        # req #2: signing up with an address that exactly matches an
        # existing `locations` row (loc-2, seeded below) points the new
        # profile at that row rather than creating a duplicate — the same
        # get-or-create behaviour used for animals/herds/reports (see
        # geo_service.get_or_create_location).
        self.fake.seed("locations", [{"id": "loc-2", **_ADDRESS_B}])
        created = profile_service.create_profile(
            "farmer-2",
            ProfileCreate(full_name="Ravi Kumar", role="FARMER", phone_number="9876500000", address=_ADDRESS_B),
        )
        self.assertEqual(created.location_id, "loc-2")
        refetched = profile_service.get_profile("farmer-2")
        self.assertEqual(refetched.location_id, "loc-2")


if __name__ == "__main__":
    unittest.main()
