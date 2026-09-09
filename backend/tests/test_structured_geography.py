"""
Case eligibility by VILLAGE ID, not by typed address.

THE BUG THIS REPLACES
---------------------
Eligibility used to be decided by comparing address text: a case's village
string against a professional's registered service-area strings. Village
names are not unique in India — there is more than one Gandamguda in Ranga
Reddy district alone — so a vet serving one of them was treated as covering
a case that came from the other. There is no amount of normalisation that
fixes this, because the two strings are genuinely identical; only an
identity comparison can tell the places apart.

So eligibility is now an ID comparison against an OpenStreetMap-sourced
gazetteer, and the tests below pin the three properties that matter:

  1. Two different villages that SHARE A NAME are not the same place.
  2. The same village reached through different spellings IS the same place,
     because both carry the same id.
  3. Accounts and cases that predate the gazetteer still work, via a name
     fallback that is used only when an id is genuinely unavailable.

Plus the distance helper that ranks eligible candidates, which must never
turn "unknown distance" into "far away".
"""
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.profile import ProfileCreate  # noqa: E402
from app.models.reference import AddressInput, LocationOut  # noqa: E402
from app.services import geo_service  # noqa: E402

DISTRICT = "Ranga Reddy"

# Two REAL, DIFFERENT settlements that share a name. This is the case that
# text matching cannot get right.
GANDAMGUDA_A = "11111111-1111-1111-1111-111111111111"
GANDAMGUDA_B = "22222222-2222-2222-2222-222222222222"
MANIKONDA = "33333333-3333-3333-3333-333333333333"


def _priority(**overrides):
    """location_priority with the arguments this suite cares about, defaulted
    to a vet registered in Ranga Reddy serving Gandamguda 'A'."""
    kwargs = {
        "primary_district": DISTRICT,
        "service_villages": ["Gandamguda"],
        "covered_districts": {DISTRICT},
        "case_district": DISTRICT,
        "case_village": "Gandamguda",
        "service_village_ids": {GANDAMGUDA_A},
        "case_village_id": GANDAMGUDA_A,
    }
    kwargs.update(overrides)
    return geo_service.location_priority(
        kwargs.pop("primary_district"),
        kwargs.pop("service_villages"),
        kwargs.pop("covered_districts"),
        kwargs.pop("case_district"),
        kwargs.pop("case_village"),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# 1. Identity, not text
# ---------------------------------------------------------------------------


class VillageIdentityTests(unittest.TestCase):
    def test_the_same_village_is_an_exact_service_area_match(self):
        self.assertEqual(_priority(), 2)

    def test_two_villages_sharing_a_name_are_not_the_same_place(self):
        # THE CASE THAT WAS BROKEN. Identical text on both sides, different
        # real places. Text matching answered "exact match"; identity answers
        # "same district, but not your service area", which is the truth.
        self.assertEqual(
            _priority(case_village_id=GANDAMGUDA_B),
            1,
            "a different village that happens to share a name must not read as an exact match",
        )

    def test_a_different_village_is_not_a_match(self):
        self.assertEqual(_priority(case_village="Manikonda", case_village_id=MANIKONDA), 1)

    def test_spelling_variants_of_the_same_village_still_match(self):
        # The whole point of an id: the typed text can differ freely.
        self.assertEqual(_priority(case_village="  gandamguda "), 2)
        self.assertEqual(_priority(case_village="GANDAMGUDA"), 2)
        self.assertEqual(_priority(case_village=""), 2)

    def test_a_professional_serving_several_villages_matches_any_of_them(self):
        self.assertEqual(
            _priority(service_village_ids={GANDAMGUDA_A, MANIKONDA}, case_village_id=MANIKONDA),
            2,
        )

    def test_an_id_miss_does_not_fall_through_to_text(self):
        # Falling back to names on an id MISS would reinstate the bug: the
        # two Gandamgudas would compare equal again by name.
        self.assertEqual(
            _priority(service_villages=["Gandamguda"], case_village_id=GANDAMGUDA_B),
            1,
        )


# ---------------------------------------------------------------------------
# 2. Accounts that predate the gazetteer keep working
# ---------------------------------------------------------------------------


class LegacyCompatibilityTests(unittest.TestCase):
    def test_a_professional_with_no_village_ids_still_matches_by_name(self):
        self.assertEqual(
            _priority(service_village_ids=set(), case_village_id=GANDAMGUDA_A),
            2,
            "an account registered before the gazetteer must not silently lose its service area",
        )

    def test_a_case_with_no_village_id_still_matches_by_name(self):
        self.assertEqual(_priority(case_village_id=None), 2)

    def test_neither_side_having_ids_is_the_old_behaviour_exactly(self):
        self.assertEqual(_priority(service_village_ids=set(), case_village_id=None), 2)
        self.assertEqual(
            _priority(service_village_ids=set(), case_village_id=None, case_village="Manikonda"), 1
        )

    def test_the_district_rules_are_untouched(self):
        # Eligibility (which cases are visible at all) is still decided by
        # district; the village only ever raises priority within it. This
        # phase must not have changed that.
        self.assertEqual(_priority(primary_district=None), 1, "an unscoped account still sees everything")
        self.assertIsNone(
            _priority(case_district="Guntur", covered_districts={DISTRICT, "Guntur"}),
            "outside the district, and someone else covers it -> excluded",
        )
        self.assertEqual(
            _priority(case_district="Guntur", covered_districts={DISTRICT}),
            1,
            "a district nobody covers must not become invisible to everyone",
        )


# ---------------------------------------------------------------------------
# 3. Distance, for ranking eligible candidates
# ---------------------------------------------------------------------------


class DistanceTests(unittest.TestCase):
    def test_a_known_distance_is_accurate(self):
        # Hyderabad -> Bengaluru, about 500 km great-circle.
        km = geo_service.haversine_km(17.3850, 78.4867, 12.9716, 77.5946)
        self.assertIsNotNone(km)
        self.assertAlmostEqual(km, 500, delta=25)

    def test_a_short_distance_is_accurate(self):
        # Gandamguda -> Manikonda, neighbouring Hyderabad suburbs.
        km = geo_service.haversine_km(17.3421, 78.3277, 17.4014, 78.3856)
        self.assertIsNotNone(km)
        self.assertAlmostEqual(km, 8.6, delta=1.5)

    def test_the_same_point_is_zero(self):
        self.assertAlmostEqual(geo_service.haversine_km(17.35, 78.33, 17.35, 78.33), 0.0, places=6)

    def test_a_missing_coordinate_is_unknown_not_far(self):
        # Returning None rather than a large sentinel matters: a sentinel
        # would quietly sort a professional whose base is unknown as though
        # they were the furthest away, which is a claim we cannot make.
        self.assertIsNone(geo_service.haversine_km(None, 78.33, 17.35, 78.33))
        self.assertIsNone(geo_service.haversine_km(17.35, None, 17.35, 78.33))
        self.assertIsNone(geo_service.haversine_km(17.35, 78.33, None, None))

    def test_unparseable_coordinates_are_unknown_rather_than_an_error(self):
        self.assertIsNone(geo_service.haversine_km("not-a-number", 78.33, 17.35, 78.33))

    def test_distance_is_symmetric(self):
        there = geo_service.haversine_km(17.3850, 78.4867, 12.9716, 77.5946)
        back = geo_service.haversine_km(12.9716, 77.5946, 17.3850, 78.4867)
        self.assertAlmostEqual(there, back, places=9)


# ---------------------------------------------------------------------------
# 4. Registration writes the ID, not just the name
# ---------------------------------------------------------------------------


class ServiceAreaRegistrationTests(unittest.TestCase):
    """A service area is only as good as what got stored. Every property
    tested above depends on `village_id` actually reaching the table."""

    def setUp(self):
        self.fake = FakeSupabase()
        patch = unittest.mock.patch.object(geo_service, "get_supabase_admin", return_value=self.fake)
        patch.start()
        self.addCleanup(patch.stop)

    def _rows(self):
        return self.fake.tables.get("vet_service_areas", [])

    def test_structured_entries_persist_their_village_id(self):
        geo_service.register_vet_coverage(
            "vet-1",
            DISTRICT,
            [
                {"name": "Gandamguda", "village_id": GANDAMGUDA_A},
                {"name": "Manikonda", "village_id": MANIKONDA},
            ],
        )
        stored = {row["village"]: row["village_id"] for row in self._rows()}
        self.assertEqual(stored, {"Gandamguda": GANDAMGUDA_A, "Manikonda": MANIKONDA})

    def test_plain_names_still_register_with_no_id(self):
        # An older client, or an internal caller that only has names. This
        # must keep working — it is the fallback path the legacy tests above
        # depend on, and rejecting it would lock those accounts out.
        geo_service.register_vet_coverage("vet-1", DISTRICT, ["Gandamguda"])
        self.assertEqual([row["village_id"] for row in self._rows()], [None])

    def test_two_villages_sharing_a_name_are_both_kept(self):
        # Deduping on text would silently discard half of this vet's declared
        # coverage — they would be shown cases from one Gandamguda and never
        # the other, with nothing in the UI to explain it.
        geo_service.register_vet_coverage(
            "vet-1",
            DISTRICT,
            [
                {"name": "Gandamguda", "village_id": GANDAMGUDA_A},
                {"name": "Gandamguda", "village_id": GANDAMGUDA_B},
            ],
        )
        self.assertEqual(
            sorted(row["village_id"] for row in self._rows()),
            sorted([GANDAMGUDA_A, GANDAMGUDA_B]),
        )

    def test_the_same_village_sent_twice_is_stored_once(self):
        geo_service.register_vet_coverage(
            "vet-1",
            DISTRICT,
            [
                {"name": "Gandamguda", "village_id": GANDAMGUDA_A},
                {"name": "gandamguda", "village_id": GANDAMGUDA_A},
            ],
        )
        self.assertEqual(len(self._rows()), 1)

    def test_read_back_gives_the_ids_eligibility_compares(self):
        geo_service.register_vet_coverage(
            "vet-1", DISTRICT, [{"name": "Gandamguda", "village_id": GANDAMGUDA_A}]
        )
        self.assertEqual(geo_service.get_service_area_village_ids("vet-1"), {GANDAMGUDA_A})
        # ...and the names still read back, for display and the legacy path.
        self.assertEqual(geo_service.get_service_area_villages("vet-1"), ["Gandamguda"])


class ProfileCreatePayloadTests(unittest.TestCase):
    """The two input shapes must collapse to one list before anything
    downstream sees them — otherwise names and ids can disagree."""

    def _payload(self, **overrides):
        data = {
            "full_name": "A Vet",
            "role": "VETERINARIAN",
            "phone_number": "9999999999",
            "address": AddressInput(village="Gandamguda", district=DISTRICT, state="Telangana"),
            "primary_district": DISTRICT,
            "professional_id_number": "TSVC-1",
        }
        data.update(overrides)
        return ProfileCreate(**data)

    def test_structured_villages_populate_the_flat_names(self):
        payload = self._payload(
            service_area_villages=[{"name": "Gandamguda", "village_id": GANDAMGUDA_A}]
        )
        self.assertEqual(payload.service_areas, ["Gandamguda"])
        self.assertEqual(payload.service_area_villages[0].village_id, GANDAMGUDA_A)

    def test_flat_names_are_promoted_to_id_less_entries(self):
        payload = self._payload(service_areas=["Gandamguda", "Manikonda"])
        self.assertEqual([v.name for v in payload.service_area_villages], ["Gandamguda", "Manikonda"])
        self.assertTrue(all(v.village_id is None for v in payload.service_area_villages))

    def test_the_five_area_cap_still_applies_to_the_structured_form(self):
        with self.assertRaises(ValueError):
            self._payload(
                service_area_villages=[{"name": f"Village {i}", "village_id": None} for i in range(6)]
            )

    def test_an_official_still_cannot_declare_service_villages(self):
        with self.assertRaises(ValueError):
            self._payload(
                role="OFFICIAL",
                department="AHD",
                designation="VAS",
                service_area_villages=[{"name": "Gandamguda", "village_id": GANDAMGUDA_A}],
            )

    def test_a_malformed_village_id_is_a_422_not_a_database_error(self):
        # The columns are typed `uuid`. Without this check the bad value
        # reaches Postgres mid-signup and the user gets a 500 after their
        # auth account already exists — the worst possible moment to fail.
        with self.assertRaises(ValueError):
            self._payload(service_area_villages=[{"name": "Gandamguda", "village_id": "not-a-uuid"}])
        with self.assertRaises(ValueError):
            self._payload(
                address=AddressInput(
                    village="Gandamguda", district=DISTRICT, state="Telangana", village_id="12345"
                )
            )

    def test_an_empty_village_id_means_no_village_chosen(self):
        payload = self._payload(service_area_villages=[{"name": "Gandamguda", "village_id": ""}])
        self.assertIsNone(payload.service_area_villages[0].village_id)

    def test_a_farmer_still_cannot_declare_service_villages(self):
        with self.assertRaises(ValueError):
            self._payload(
                role="FARMER",
                primary_district=None,
                professional_id_number=None,
                service_area_villages=[{"name": "Gandamguda", "village_id": GANDAMGUDA_A}],
            )


# ---------------------------------------------------------------------------
# 5. Which coordinate a case is measured from, and how unknowns rank
# ---------------------------------------------------------------------------


def _location(**overrides):
    data = {
        "id": "loc-1",
        "village": "Gandamguda",
        "block": None,
        "district": DISTRICT,
        "state": "Telangana",
        "latitude": 17.3421,
        "longitude": 78.3277,
    }
    data.update(overrides)
    return LocationOut(**data)


class CaseCoordinateTests(unittest.TestCase):
    def test_the_reports_own_pin_wins_over_the_village_centre(self):
        # The farmer pinned the incident site. That is a statement about
        # where this case is; the village coordinate is only where the
        # village is.
        lat, lon = geo_service.case_coordinates({"latitude": 17.40, "longitude": 78.38}, _location())
        self.assertEqual((lat, lon), (17.40, 78.38))

    def test_the_village_centre_is_used_when_the_report_has_no_pin(self):
        lat, lon = geo_service.case_coordinates({"latitude": None, "longitude": None}, _location())
        self.assertEqual((lat, lon), (17.3421, 78.3277))

    def test_half_a_pin_is_no_pin(self):
        lat, lon = geo_service.case_coordinates({"latitude": 17.40, "longitude": None}, _location())
        self.assertEqual((lat, lon), (17.3421, 78.3277))

    def test_nothing_known_stays_nothing_known(self):
        self.assertEqual(
            geo_service.case_coordinates({}, _location(latitude=None, longitude=None)), (None, None)
        )
        self.assertEqual(geo_service.case_coordinates(None, None), (None, None))


class DistanceRankingTests(unittest.TestCase):
    def test_nearer_sorts_first(self):
        self.assertLess(geo_service.distance_sort_key(3.0), geo_service.distance_sort_key(40.0))

    def test_an_unknown_distance_sorts_after_every_known_one(self):
        # Including after a very large known distance: this expresses "we
        # could not confirm proximity", not "it is 900 km away".
        self.assertGreater(geo_service.distance_sort_key(None), geo_service.distance_sort_key(900.0))

    def test_unknown_distances_do_not_reorder_among_themselves(self):
        # They compare equal, so the sort stays stable and the caller's next
        # key (creation time) decides — exactly the ordering these cases had
        # before coordinates existed.
        self.assertEqual(geo_service.distance_sort_key(None), geo_service.distance_sort_key(None))

    def test_zero_is_not_confused_with_unknown(self):
        self.assertLess(geo_service.distance_sort_key(0.0), geo_service.distance_sort_key(None))


if __name__ == "__main__":
    unittest.main()
