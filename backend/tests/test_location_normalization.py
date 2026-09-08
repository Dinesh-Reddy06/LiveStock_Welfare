"""
Canonical location handling: the reference dataset, the normalizer, and the
get-or-create path that stops one real village becoming several rows.

The bug these guard against is not hypothetical. In this deployment's live
data, Gandamguda in Ranga Reddy existed as FOUR `locations` rows differing
only by letter case ("telangana"/"Telangana") and district spelling
("ranga reddy"/"rangareddy"), splitting five profiles, three reports and an
alert between them. Because the surveillance engine and the geospatial
rollup both group by exact `location_id`, that silently disabled clustering
for that village.
"""
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402
from app.models.reference import AddressInput  # noqa: E402
from app.services import geo_service, location_reference as lr  # noqa: E402
from tests.fake_supabase import FakeSupabase  # noqa: E402


class ReferenceDatasetTests(unittest.TestCase):
    def test_covers_every_state_and_union_territory(self):
        names = lr.list_state_names()
        self.assertEqual(len(names), 36, "India has 28 states + 8 union territories")
        for expected in ("Andhra Pradesh", "Telangana", "Kerala", "Delhi", "Ladakh"):
            self.assertIn(expected, names)

    def test_states_are_sorted_and_carry_districts_and_a_centroid(self):
        states = lr.list_states()
        self.assertEqual([s["name"] for s in states], sorted(s["name"] for s in states))
        for state in states:
            self.assertTrue(state["districts"], f"{state['name']} has no districts")
            # Centroids must at least fall inside India's bounding box.
            self.assertTrue(6.0 <= state["latitude"] <= 37.5, state["name"])
            self.assertTrue(68.0 <= state["longitude"] <= 97.5, state["name"])

    def test_district_lists_are_sorted_and_unique(self):
        for state in lr.list_states():
            districts = state["districts"]
            self.assertEqual(districts, sorted(districts), state["name"])
            self.assertEqual(len(districts), len(set(districts)), state["name"])

    def test_known_district_counts(self):
        self.assertEqual(len(lr.districts_for("Telangana")), 33)
        self.assertIn("Ranga Reddy", lr.districts_for("Telangana"))
        self.assertIn("Sri Potti Sriramulu Nellore", lr.districts_for("Andhra Pradesh"))

    def test_districts_for_an_unknown_state_is_empty_not_an_error(self):
        self.assertEqual(lr.districts_for("Atlantis"), [])
        self.assertEqual(lr.districts_for(None), [])


class StateAndDistrictResolutionTests(unittest.TestCase):
    def test_case_and_spacing_variants_resolve(self):
        for typed in ("Telangana", "telangana", "TELANGANA", "  Telangana  "):
            self.assertEqual(lr.canonical_state(typed), "Telangana")

    def test_punctuation_and_spacing_variants_of_a_district_resolve(self):
        for typed in ("Ranga Reddy", "ranga reddy", "rangareddy", "RANGA  REDDY"):
            self.assertEqual(lr.canonical_district("Telangana", typed), "Ranga Reddy")

    def test_renamed_and_colloquial_districts_resolve_through_aliases(self):
        cases = [
            ("Andhra Pradesh", "Nellore", "Sri Potti Sriramulu Nellore"),
            ("Andhra Pradesh", "Kadapa", "YSR Kadapa"),
            ("Uttar Pradesh", "Allahabad", "Prayagraj"),
            ("Karnataka", "Bangalore Urban", "Bengaluru Urban"),
            ("Maharashtra", "Aurangabad", "Chhatrapati Sambhajinagar"),
        ]
        for state, typed, expected in cases:
            self.assertEqual(lr.canonical_district(state, typed), expected, typed)

    def test_former_state_names_resolve(self):
        self.assertEqual(lr.canonical_state("Orissa"), "Odisha")
        self.assertEqual(lr.canonical_state("Pondicherry"), "Puducherry")

    def test_district_lookup_is_scoped_to_its_state(self):
        # Hamirpur exists in both Himachal Pradesh and Uttar Pradesh.
        self.assertEqual(lr.canonical_district("Himachal Pradesh", "Hamirpur"), "Hamirpur")
        self.assertEqual(lr.canonical_district("Uttar Pradesh", "Hamirpur"), "Hamirpur")
        self.assertIsNone(lr.canonical_district("Kerala", "Hamirpur"))

    def test_a_name_meaning_different_districts_in_different_states_is_not_guessed(self):
        # "Aurangabad" is a district of Bihar in its own right, AND the former
        # name of Maharashtra's Chhatrapati Sambhajinagar. Without a state
        # there is no safe answer, so none is given.
        self.assertIsNone(lr.canonical_district_unambiguous("Aurangabad"))
        # With the state supplied, both resolve correctly.
        self.assertEqual(lr.canonical_district("Bihar", "Aurangabad"), "Aurangabad")
        self.assertEqual(
            lr.canonical_district("Maharashtra", "Aurangabad"), "Chhatrapati Sambhajinagar"
        )

    def test_a_name_spelled_identically_everywhere_resolves_to_itself(self):
        # Same name in two states, but the canonical string is the same
        # either way, so there is nothing to get wrong.
        self.assertEqual(lr.canonical_district_unambiguous("Hamirpur"), "Hamirpur")

    def test_unambiguous_district_resolves_without_a_state(self):
        self.assertEqual(lr.canonical_district_unambiguous("rangareddy"), "Ranga Reddy")
        self.assertEqual(lr.canonical_district_unambiguous("Nellore"), "Sri Potti Sriramulu Nellore")

    def test_unresolvable_names_are_kept_rather_than_rejected(self):
        # A genuinely new district, or a state this snapshot predates, must
        # not stop someone reporting.
        result = lr.canonicalize_address("Telangana", "Brand New District", "Somewhere")
        self.assertEqual(result["state"], "Telangana")
        self.assertEqual(result["district"], "Brand New District")


class VillageNormalizationTests(unittest.TestCase):
    def test_case_and_whitespace_are_normalized(self):
        for typed in ("Gandamguda", "gandamguda", "GANDAMGUDA", "  gandamguda  ", "Gandamguda"):
            self.assertEqual(lr.title_case_name(typed), "Gandamguda")

    def test_internal_double_spaces_collapse(self):
        self.assertEqual(lr.title_case_name("New  Colony   Road"), "New Colony Road")

    def test_acronyms_and_mixed_case_are_left_alone(self):
        self.assertEqual(lr.title_case_name("NTR Nagar"), "NTR Nagar")
        self.assertEqual(lr.title_case_name("McLeod Ganj"), "McLeod Ganj")

    def test_connecting_words_stay_lowercase_unless_leading(self):
        self.assertEqual(lr.title_case_name("village of hope"), "Village of Hope")

    def test_empty_input_is_empty_not_an_error(self):
        self.assertEqual(lr.title_case_name(None), "")
        self.assertEqual(lr.title_case_name("   "), "")


class DedupeKeyTests(unittest.TestCase):
    def test_the_four_live_gandamguda_variants_share_one_key(self):
        variants = [
            ("telangana", "ranga reddy", "gandamguda"),
            ("Telangana", "ranga reddy", "gandamguda"),
            ("telangana", "rangareddy", "gandamguda"),
            ("Telangana", "rangareddy", "gandamguda"),
        ]
        keys = {lr.dedupe_key(*variant) for variant in variants}
        self.assertEqual(len(keys), 1, "these are all one real village")

    def test_alias_and_official_name_share_one_key(self):
        self.assertEqual(
            lr.dedupe_key("andhra pradesh", "nellore", "kandukur"),
            lr.dedupe_key("Andhra Pradesh", "Sri Potti Sriramulu Nellore", "Kandukur"),
        )

    def test_genuinely_different_places_keep_different_keys(self):
        base = lr.dedupe_key("Telangana", "Ranga Reddy", "Gandamguda")
        self.assertNotEqual(base, lr.dedupe_key("Telangana", "Ranga Reddy", "Shamshabad"))
        self.assertNotEqual(base, lr.dedupe_key("Telangana", "Medak", "Gandamguda"))
        self.assertNotEqual(base, lr.dedupe_key("Karnataka", "Ranga Reddy", "Gandamguda"))

    def test_block_participates_in_identity(self):
        self.assertNotEqual(
            lr.dedupe_key("Telangana", "Ranga Reddy", "Gandamguda", block="North"),
            lr.dedupe_key("Telangana", "Ranga Reddy", "Gandamguda", block="South"),
        )


class GetOrCreateLocationTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        patcher = unittest.mock.patch.object(geo_service, "get_supabase_admin", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

    def _resolve(self, state, district, village, block=None):
        return geo_service.get_or_create_location(
            AddressInput(state=state, district=district, village=village, block=block)
        )

    def test_first_write_creates_one_canonical_row(self):
        location_id = self._resolve("telangana", "rangareddy", "  GANDAMGUDA ")
        rows = self.fake.tables["locations"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "Telangana")
        self.assertEqual(rows[0]["district"], "Ranga Reddy")
        self.assertEqual(rows[0]["village"], "Gandamguda")
        self.assertEqual(rows[0]["id"], location_id)

    def test_every_spelling_variant_resolves_to_the_same_row(self):
        ids = {
            self._resolve("telangana", "ranga reddy", "gandamguda"),
            self._resolve("Telangana", "rangareddy", "GANDAMGUDA"),
            self._resolve("TELANGANA", "Ranga  Reddy", " Gandamguda "),
            self._resolve("Telangana", "Ranga Reddy", "Gandamguda"),
        }
        self.assertEqual(len(ids), 1, "one real village must be one row")
        self.assertEqual(len(self.fake.tables["locations"]), 1)

    def test_a_genuinely_new_village_creates_a_second_row(self):
        self._resolve("Telangana", "Ranga Reddy", "Gandamguda")
        self._resolve("Telangana", "Ranga Reddy", "Shamshabad")
        self.assertEqual(len(self.fake.tables["locations"]), 2)

    def test_same_village_name_in_another_district_stays_separate(self):
        first = self._resolve("Telangana", "Ranga Reddy", "Ramapuram")
        second = self._resolve("Telangana", "Medak", "Ramapuram")
        self.assertNotEqual(first, second)

    def test_an_existing_uncanonical_row_is_still_matched(self):
        # Rows written before canonicalization existed must keep resolving,
        # otherwise the migration would have to run before the code ships.
        self.fake.seed(
            "locations",
            [{"id": "legacy", "village": "gandamguda", "block": None,
              "district": "Ranga Reddy", "state": "Telangana"}],
        )
        self.assertEqual(self._resolve("Telangana", "Ranga Reddy", "Gandamguda"), "legacy")
        self.assertEqual(len(self.fake.tables["locations"]), 1)


class CoverageDistrictCanonicalizationTests(unittest.TestCase):
    """A professional's declared district must be stored the same way a
    report's district is, or district-based case routing silently matches
    nothing."""

    def setUp(self):
        self.fake = FakeSupabase()
        patcher = unittest.mock.patch.object(geo_service, "get_supabase_admin", return_value=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

    def test_vet_coverage_is_stored_canonically(self):
        geo_service.register_vet_coverage("vet-1", "nellore", ["kandukur"])
        self.assertEqual(geo_service.get_vet_districts("vet-1"), ["Sri Potti Sriramulu Nellore"])
        self.assertEqual(geo_service.get_service_area_villages("vet-1"), ["Kandukur"])

    def test_official_jurisdiction_is_stored_canonically(self):
        geo_service.register_official_jurisdiction("official-1", "rangareddy")
        self.assertEqual(geo_service.get_official_districts("official-1"), ["Ranga Reddy"])

    def test_a_vets_district_matches_the_district_reports_are_filed_under(self):
        geo_service.register_vet_coverage("vet-1", "Nellore", ["Kandukur"])
        location_id = geo_service.get_or_create_location(
            AddressInput(state="andhra pradesh", district="nellore", village="kandukur")
        )
        report_district = self.fake.tables["locations"][0]["district"]
        self.assertEqual(geo_service.get_vet_districts("vet-1"), [report_district])
        self.assertTrue(location_id)


if __name__ == "__main__":
    unittest.main()
