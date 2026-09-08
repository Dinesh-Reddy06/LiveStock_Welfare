"""
PHASE 1 (2026) — SIH-2026 LIVESTOCK HEALTH SURVEILLANCE, core fixes pass.

Focused service-layer coverage for geo_service.py's new registration-once
coverage model (items 3/7/9/10) and the location-priority tiering it feeds
into for case filtering/sorting (item 8), which aren't already exercised in
detail elsewhere:

  - register_vet_coverage: writes 1-5 deduped service-area villages under a
    single required primary district (max-5 enforcement, item 7); replace-
    all semantics; rejects an empty district or zero villages.
  - register_official_jurisdiction: writes exactly one required jurisdiction
    district (item 10); replace-all semantics; rejects an empty district.
  - get_primary_district / get_service_area_villages: read back what was
    registered; `None`/empty for an unscoped (pre-Phase-1 / never
    registered) account, per the existing compatibility fallback.
  - location_priority: the pure tiering function itself (item 8) --
    unscoped, exact-village match, same-district-non-exact, uncovered-
    district fallback, and outside-a-covered-district exclusion.

Higher-level "does the case list/sort actually use this" coverage lives in
test_geo_routing.py and test_para_vet_and_care_records.py; this file is
the unit-level complement, run against the in-memory FakeSupabase client
for the same reason as every other service-layer test in this directory
(the real `supabase`/`fastapi` packages cannot be installed in this
sandbox -- no network egress).
"""

# NOTE on district names: addresses are canonicalized on write (see
# app/services/location_reference.py), so an input of "Nellore" is STORED and
# returned as its official LGD name, "Sri Potti Sriramulu Nellore". Inputs
# below deliberately keep using the everyday name — that mapping is part of
# what these tests cover.
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.services import geo_service  # noqa: E402
from app.services.geo_service import ServiceAreaError  # noqa: E402

VET_1 = "vet-1"
OFFICIAL_1 = "official-1"


class _BaseTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patch = unittest.mock.patch.object(geo_service, "get_supabase_admin", return_value=self.fake)
        self._patch.start()
        self.addCleanup(self._patch.stop)


class RegisterVetCoverageTestCase(_BaseTestCase):
    def test_valid_registration_persists_district_and_villages(self):
        geo_service.register_vet_coverage(VET_1, "Nellore", ["Kandukur", "Ongole"])
        self.assertEqual(geo_service.get_vet_districts(VET_1), ["Sri Potti Sriramulu Nellore"])
        self.assertEqual(geo_service.get_service_area_villages(VET_1), ["Kandukur", "Ongole"])

    def test_every_row_shares_the_same_district(self):
        geo_service.register_vet_coverage(VET_1, "Nellore", ["Kandukur", "Ongole", "Atmakur"])
        rows = [r for r in self.fake.tables["vet_service_areas"] if r["vet_id"] == VET_1]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["district"] == "Sri Potti Sriramulu Nellore" for r in rows))

    def test_exactly_five_villages_accepted(self):
        villages = [f"Village {i}" for i in range(5)]
        geo_service.register_vet_coverage(VET_1, "Nellore", villages)
        self.assertEqual(len(geo_service.get_service_area_villages(VET_1)), 5)

    def test_more_than_five_villages_rejected(self):
        villages = [f"Village {i}" for i in range(6)]
        with self.assertRaises(ServiceAreaError) as ctx:
            geo_service.register_vet_coverage(VET_1, "Nellore", villages)
        self.assertEqual(ctx.exception.status_code, 422)
        # Rejected atomically -- nothing partially written.
        self.assertEqual(geo_service.get_service_area_villages(VET_1), [])

    def test_zero_villages_rejected(self):
        with self.assertRaises(ServiceAreaError):
            geo_service.register_vet_coverage(VET_1, "Nellore", [])

    def test_blank_villages_are_dropped_before_counting(self):
        with self.assertRaises(ServiceAreaError):
            geo_service.register_vet_coverage(VET_1, "Nellore", ["   ", ""])

    def test_duplicate_villages_deduped_case_and_whitespace_insensitively(self):
        geo_service.register_vet_coverage(VET_1, "Nellore", ["Kandukur", "kandukur", "  Kandukur  "])
        self.assertEqual(geo_service.get_service_area_villages(VET_1), ["Kandukur"])

    def test_empty_district_rejected(self):
        with self.assertRaises(ServiceAreaError):
            geo_service.register_vet_coverage(VET_1, "   ", ["Kandukur"])

    def test_registering_again_is_replace_all_not_additive(self):
        # There is no API path to call this twice for the same profile any
        # more (item 3: registered once, never re-editable) -- this proves
        # the underlying write itself is still safely idempotent/replace-all
        # rather than accumulating duplicate rows, matching
        # register_official_jurisdiction's equivalent guarantee below.
        geo_service.register_vet_coverage(VET_1, "Nellore", ["Kandukur"])
        geo_service.register_vet_coverage(VET_1, "Guntur", ["Guntur Town"])
        self.assertEqual(geo_service.get_vet_districts(VET_1), ["Guntur"])
        self.assertEqual(geo_service.get_service_area_villages(VET_1), ["Guntur Town"])


class RegisterOfficialJurisdictionTestCase(_BaseTestCase):
    def test_valid_registration_persists_district(self):
        geo_service.register_official_jurisdiction(OFFICIAL_1, "Nellore")
        self.assertEqual(geo_service.get_official_districts(OFFICIAL_1), ["Sri Potti Sriramulu Nellore"])

    def test_empty_district_rejected(self):
        with self.assertRaises(ServiceAreaError):
            geo_service.register_official_jurisdiction(OFFICIAL_1, "")

    def test_only_one_district_row_is_ever_stored(self):
        geo_service.register_official_jurisdiction(OFFICIAL_1, "Nellore")
        rows = [r for r in self.fake.tables["official_jurisdictions"] if r["official_id"] == OFFICIAL_1]
        self.assertEqual(len(rows), 1)

    def test_registering_again_is_replace_all(self):
        geo_service.register_official_jurisdiction(OFFICIAL_1, "Nellore")
        geo_service.register_official_jurisdiction(OFFICIAL_1, "Guntur")
        self.assertEqual(geo_service.get_official_districts(OFFICIAL_1), ["Guntur"])


class GetPrimaryDistrictTestCase(_BaseTestCase):
    def test_returns_none_for_unregistered_vet(self):
        self.assertIsNone(geo_service.get_primary_district("VETERINARIAN", "nobody"))

    def test_returns_none_for_unregistered_official(self):
        self.assertIsNone(geo_service.get_primary_district("OFFICIAL", "nobody"))

    def test_returns_none_for_a_role_this_does_not_apply_to(self):
        self.assertIsNone(geo_service.get_primary_district("FARMER", "farmer-1"))

    def test_returns_the_registered_district_for_vet(self):
        geo_service.register_vet_coverage(VET_1, "Nellore", ["Kandukur"])
        self.assertEqual(geo_service.get_primary_district("VETERINARIAN", VET_1), "Sri Potti Sriramulu Nellore")

    def test_returns_the_registered_district_for_para_vet(self):
        # Para-Vet shares the exact same vet_service_areas table/model as
        # Veterinarian (item 9: "same model as vet").
        geo_service.register_vet_coverage("paravet-1", "Guntur", ["Guntur Town"])
        self.assertEqual(geo_service.get_primary_district("PARA_VET", "paravet-1"), "Guntur")

    def test_returns_the_registered_district_for_official(self):
        geo_service.register_official_jurisdiction(OFFICIAL_1, "Nellore")
        self.assertEqual(geo_service.get_primary_district("OFFICIAL", OFFICIAL_1), "Sri Potti Sriramulu Nellore")


class LocationPriorityTestCase(unittest.TestCase):
    """Pure-function unit tests for geo_service.location_priority (item 8) --
    each documented tier in isolation, independent of any DB/case-listing
    plumbing."""

    def test_unscoped_account_gets_tier_one_for_any_case(self):
        self.assertEqual(
            geo_service.location_priority(None, [], set(), "Any District", "Any Village"), 1
        )

    def test_exact_village_match_in_primary_district_is_tier_two(self):
        self.assertEqual(
            geo_service.location_priority("Nellore", ["Kandukur"], {"Nellore"}, "Nellore", "Kandukur"), 2
        )

    def test_village_match_is_case_and_whitespace_insensitive(self):
        self.assertEqual(
            geo_service.location_priority("Nellore", ["Kandukur"], {"Nellore"}, "Nellore", "  kandukur  "), 2
        )

    def test_same_district_without_exact_village_match_is_tier_one(self):
        self.assertEqual(
            geo_service.location_priority("Nellore", ["Kandukur"], {"Nellore"}, "Nellore", "Some Other Village"), 1
        )

    def test_outside_district_but_uncovered_by_anyone_is_tier_one_fallback(self):
        self.assertEqual(
            geo_service.location_priority("Nellore", ["Kandukur"], {"Nellore"}, "Guntur", "Guntur Town"), 1
        )

    def test_outside_district_and_covered_by_someone_is_excluded(self):
        self.assertIsNone(
            geo_service.location_priority("Nellore", ["Kandukur"], {"Nellore", "Guntur"}, "Guntur", "Guntur Town"),
        )

    def test_missing_case_district_never_excludes(self):
        # A case whose location couldn't be resolved to a district at all
        # must never be silently hidden -- treated like the uncovered-
        # district fallback.
        self.assertEqual(
            geo_service.location_priority("Nellore", ["Kandukur"], {"Nellore"}, None, None), 1
        )


if __name__ == "__main__":
    unittest.main()
