"""
Service-layer tests for the FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS
(2026) — covers the section 20 testing checklist items not already
exercised by test_profile_model.py, test_animal_herd_models.py,
test_reference_and_profile_location.py, test_weather.py, and
test_para_vet_and_care_records.py:

  - get_or_create_location's dedupe-by-exact-match-or-insert behaviour
  - a Vet/Para-Vet/Official's registered coverage (primary district, plus
    service-area villages for Vet/Para-Vet) is set explicitly, once, at
    signup, and is immune to later profile updates (see
    RegisteredCoverageIsSetOnceTestCase -- reworked for PHASE 1 (2026),
    items 3/7/9/10, which replaced the auto-fold-from-address behaviour this
    class used to test with explicit registration; see
    test_phase1_coverage_registration.py for focused geo_service-level
    coverage of register_vet_coverage/register_official_jurisdiction/
    location_priority themselves)
  - Diagnostic Center/Lab registration + district-scoped visibility + the
    explicit empty state (never inventing a facility)
  - Geospatial risk rollup uses real report/alert data, never fabricated
    coordinates

Exercised against the in-memory FakeSupabase client, same as every other
service-layer test in this directory (see fake_supabase.py's docstring).
"""

# NOTE on district names: addresses are canonicalized on write (see
# app/services/location_reference.py), so an input of "Nellore" is STORED and
# returned as its official LGD name, "Sri Potti Sriramulu Nellore". Inputs
# below deliberately keep using the everyday name — that mapping is part of
# what these tests cover.
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.facility import FacilityCreate  # noqa: E402
from app.models.profile import ProfileCreate, ProfileUpdate  # noqa: E402
from app.services import facility_service, geo_service, health_report_service, official_service, profile_service  # noqa: E402

_MODULES_USING_SUPABASE_ADMIN = [
    facility_service,
    geo_service,
    health_report_service,
    official_service,
    profile_service,
]

_ADDRESS = {"village": "Kandukur", "block": "Kandukur Block", "district": "Nellore", "state": "Andhra Pradesh"}


class _BaseTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])


class GetOrCreateLocationTestCase(_BaseTestCase):
    def test_creates_a_new_row_when_no_exact_match_exists(self):
        location_id = geo_service.get_or_create_location(geo_service.AddressInput(**_ADDRESS))
        self.assertEqual(len(self.fake.tables["locations"]), 1)
        row = self.fake.tables["locations"][0]
        self.assertEqual(row["id"], location_id)
        self.assertEqual(row["village"], "Kandukur")

    def test_reuses_an_existing_row_with_the_exact_same_address(self):
        first = geo_service.get_or_create_location(geo_service.AddressInput(**_ADDRESS))
        second = geo_service.get_or_create_location(geo_service.AddressInput(**_ADDRESS))
        self.assertEqual(first, second)
        self.assertEqual(len(self.fake.tables["locations"]), 1)

    def test_a_different_block_does_not_match(self):
        first = geo_service.get_or_create_location(geo_service.AddressInput(**_ADDRESS))
        second = geo_service.get_or_create_location(
            geo_service.AddressInput(**{**_ADDRESS, "block": "Different Block"})
        )
        self.assertNotEqual(first, second)

    def test_no_block_does_not_match_a_row_that_has_one(self):
        with_block = geo_service.get_or_create_location(geo_service.AddressInput(**_ADDRESS))
        without_block = geo_service.get_or_create_location(
            geo_service.AddressInput(**{k: v for k, v in _ADDRESS.items() if k != "block"})
        )
        self.assertNotEqual(with_block, without_block)


class RegisteredCoverageIsSetOnceTestCase(_BaseTestCase):
    """PHASE 1 (2026), items 3/7/9/10 -- supersedes the old "auto-fold own
    address's district into coverage" behaviour this class used to test
    (that auto-derivation, and the additive manual-district-editing UI it
    fed into, no longer exist). A Vet/Para-Vet/Official now explicitly
    registers their own primary district (+ service-area villages, for
    Vet/Para-Vet) ONCE at signup, via ProfileCreate's role-specific fields
    -- never derived from their address, and never editable afterward."""

    def test_vet_signup_registers_their_declared_primary_district_and_villages(self):
        profile_service.create_profile(
            "vet-1",
            ProfileCreate(
                full_name="Dr. Vet",
                role="VETERINARIAN",
                phone_number="9876543210",
                address=_ADDRESS,
                primary_district="Nellore",
                service_areas=["Kandukur", "Ongole"],
                professional_id_number="VCI-12345",
            ),
        )
        self.assertEqual(geo_service.get_vet_districts("vet-1"), ["Sri Potti Sriramulu Nellore"])
        self.assertEqual(geo_service.get_service_area_villages("vet-1"), ["Kandukur", "Ongole"])

    def test_official_signup_registers_their_declared_jurisdiction_district(self):
        profile_service.create_profile(
            "official-1",
            ProfileCreate(
                full_name="An Official",
                role="OFFICIAL",
                phone_number="9876543210",
                address=_ADDRESS,
                primary_district="Nellore",
                department="Department of Animal Husbandry",
                designation="District Veterinary Officer",
                professional_id_number="GOVT-EMP-1",
            ),
        )
        self.assertEqual(geo_service.get_official_districts("official-1"), ["Sri Potti Sriramulu Nellore"])

    def test_farmer_signup_never_touches_service_areas(self):
        profile_service.create_profile(
            "farmer-1",
            ProfileCreate(full_name="A Farmer", role="FARMER", phone_number="9876543210", address=_ADDRESS),
        )
        self.assertEqual(geo_service.get_vet_districts("farmer-1"), [])

    def test_updating_profile_never_touches_registered_coverage(self):
        # PHASE 1 (item 3, "prototype location rule"): registered coverage
        # is display-only after signup -- ProfileUpdate doesn't even accept
        # coverage fields any more (see its docstring), so a name/language/
        # phone-only update must leave the vet's registered district and
        # service areas completely untouched.
        profile_service.create_profile(
            "vet-1",
            ProfileCreate(
                full_name="Dr. Vet",
                role="VETERINARIAN",
                phone_number="9876543210",
                address=_ADDRESS,
                primary_district="Nellore",
                service_areas=["Kandukur"],
                professional_id_number="VCI-12345",
            ),
        )
        profile_service.update_profile(
            "vet-1",
            ProfileUpdate(full_name="Dr. Vet M.D.", preferred_language="hi", phone_number="9876543210"),
        )
        self.assertEqual(geo_service.get_vet_districts("vet-1"), ["Sri Potti Sriramulu Nellore"])
        self.assertEqual(geo_service.get_service_area_villages("vet-1"), ["Kandukur"])


class DiagnosticCenterRegistrationTestCase(_BaseTestCase):
    """req #10: a lightweight, self-service registration directory —
    district-scoped visibility, an explicit empty state, never invented
    facilities."""

    def test_registering_a_center_creates_its_own_address(self):
        facility = facility_service.create_facility(
            FacilityCreate(name="Nellore Diagnostic Lab", facility_type="LABORATORY", address=_ADDRESS, phone_number="080-1234")
        )
        self.assertEqual(facility.location.district, "Sri Potti Sriramulu Nellore")
        self.assertEqual(facility.name, "Nellore Diagnostic Lab")

    def test_listing_filtered_to_a_district_with_no_registered_centers_is_empty(self):
        facility_service.create_facility(
            FacilityCreate(name="Nellore Diagnostic Lab", facility_type="LABORATORY", address=_ADDRESS)
        )
        result = facility_service.list_facilities(district="Some Unrelated District")
        self.assertEqual(result, [])

    def test_listing_filtered_to_the_registered_district_finds_it(self):
        facility_service.create_facility(
            FacilityCreate(name="Nellore Diagnostic Lab", facility_type="LABORATORY", address=_ADDRESS)
        )
        result = facility_service.list_facilities(district="Nellore")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].name, "Nellore Diagnostic Lab")

    def test_two_centers_registered_in_different_districts_stay_district_scoped(self):
        facility_service.create_facility(
            FacilityCreate(name="Nellore Lab", facility_type="LABORATORY", address=_ADDRESS)
        )
        other_address = {"village": "Ongole", "district": "Prakasam", "state": "Andhra Pradesh"}
        facility_service.create_facility(
            FacilityCreate(name="Prakasam Clinic", facility_type="CLINIC", address=other_address)
        )
        nellore_only = facility_service.list_facilities(district="Nellore")
        self.assertEqual([f.name for f in nellore_only], ["Nellore Lab"])


class GeospatialRiskTestCase(_BaseTestCase):
    """req #17: real report/alert-derived risk ranking, never a fabricated
    map/coordinates (this deployment has no reliably-populated lat/lon)."""

    def _iso(self, days_ago: float = 1) -> str:
        return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()

    def test_never_claims_to_have_coordinates(self):
        data = official_service.get_geospatial_risk("official-1")
        self.assertFalse(data.has_coordinates)

    def test_district_with_more_severe_reports_ranks_higher(self):
        self.fake.seed(
            "locations",
            [
                {"id": "loc-hot", "village": "Hotville", "block": None, "district": "Hot District", "state": "AP"},
                {"id": "loc-cold", "village": "Coldville", "block": None, "district": "Cold District", "state": "AP"},
            ],
        )
        self.fake.seed(
            "health_reports",
            [
                {"id": f"hot-{i}", "reporter_id": "farmer-1", "location_id": "loc-hot", "animal_type": "CATTLE",
                 "affected_count": 2, "death_count": 1, "triage_level": "URGENT", "risk_score": 9,
                 "condition_trend": "WORSENING", "description": None, "animal_id": None, "herd_id": None,
                 "created_at": self._iso(1)}
                for i in range(3)
            ]
            + [
                {"id": "cold-1", "reporter_id": "farmer-1", "location_id": "loc-cold", "animal_type": "CATTLE",
                 "affected_count": 1, "death_count": 0, "triage_level": "LOW", "risk_score": 1,
                 "condition_trend": "STABLE", "description": None, "animal_id": None, "herd_id": None,
                 "created_at": self._iso(1)}
            ],
        )
        data = official_service.get_geospatial_risk("official-1")
        by_district = {d.district: d for d in data.districts}
        self.assertGreater(by_district["Hot District"].risk_score, by_district["Cold District"].risk_score)
        self.assertEqual(data.districts[0].district, "Hot District")
        self.assertEqual(data.districts[0].rank, 1)

    def test_scoped_official_only_sees_their_jurisdiction(self):
        self.fake.seed(
            "locations",
            [
                {"id": "loc-hot", "village": "Hotville", "block": None, "district": "Hot District", "state": "AP"},
                {"id": "loc-else", "village": "Elsewhere", "block": None, "district": "Somewhere Else", "state": "AP"},
            ],
        )
        self.fake.seed(
            "health_reports",
            [{"id": "hot-1", "reporter_id": "farmer-1", "location_id": "loc-hot", "animal_type": "CATTLE",
              "affected_count": 1, "death_count": 0, "triage_level": "LOW", "risk_score": 1,
              "condition_trend": "STABLE", "description": None, "animal_id": None, "herd_id": None,
              "created_at": self._iso(1)}],
        )
        geo_service.set_official_districts("official-scoped", ["Somewhere Else"])
        data = official_service.get_geospatial_risk("official-scoped")
        self.assertEqual(data.districts, [])


if __name__ == "__main__":
    unittest.main()
