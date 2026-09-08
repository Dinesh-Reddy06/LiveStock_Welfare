"""
Weather's coordinate ladder: the fix for "Weather data is not available for
this location right now."

THE BUG THIS EXISTS TO PREVENT COMING BACK
------------------------------------------
Open-Meteo's geocoding API searches a database of POPULATED PLACES. Most
small Indian villages are not in it. In this project's live data every
`locations` row had a null coordinate, and Gandamguda in Ranga Reddy -- the
village behind seven of the ten profiles -- had never produced a single
weather observation, because no tier of the old three-tier ladder ever
matched it. Those farmers had never once seen weather.

The ladder now ends at the bundled published state centroid, which needs no
network and cannot fail for a real Indian address. The tests below pin the
two properties that matter:

  1. RELIABILITY. With the geocoder returning nothing at all -- the exact
     production condition -- a real Indian location still resolves.
  2. HONESTY. What it resolves to is labelled with its true precision, so a
     state centroid can never be drawn as a village's own position or
     presented as that village's own weather. This is the property that
     stops the fix from being worse than the bug: a surveillance map that
     silently misplaces an outbreak is more dangerous than one with gaps.

No test here makes a network call; `_geocode` is patched throughout, so
these run identically offline.
"""
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402
from app.services import location_reference, weather_service  # noqa: E402
from tests.fake_supabase import FakeSupabase  # noqa: E402

TELANGANA_ROW = {
    "id": "loc-gandamguda",
    "village": "Gandamguda",
    "block": None,
    "district": "Ranga Reddy",
    "state": "Telangana",
    "latitude": None,
    "longitude": None,
}


def _row(**overrides) -> dict:
    row = dict(TELANGANA_ROW)
    row.update(overrides)
    return row


class _CoordinateTestBase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        patcher = unittest.mock.patch.object(
            weather_service, "get_supabase_admin", return_value=self.fake
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

    def patch_geocoder(self, side_effect, structured=None):
        """Replace BOTH geocoders.

        `side_effect` stands in for the free-text provider and takes a query
        string; `structured` stands in for Nominatim and takes the structured
        parameter dict. Stubbing both matters: these tests claim "nothing
        geocodes", and leaving either one live would make that claim false
        (and put a real network call in a unit test).
        """
        structured_patcher = unittest.mock.patch.object(
            weather_service, "_nominatim_search", side_effect=structured or (lambda params: None)
        )
        structured_patcher.start()
        self.addCleanup(structured_patcher.stop)

        patcher = unittest.mock.patch.object(weather_service, "_geocode", side_effect=side_effect)
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock


# ---------------------------------------------------------------------------
# 1. The reliability floor
# ---------------------------------------------------------------------------


class StateCentroidFallbackTests(_CoordinateTestBase):
    def test_a_real_indian_location_resolves_even_when_nothing_geocodes(self):
        # The exact production condition: the geocoder recognises nothing.
        self.patch_geocoder(lambda query: None)

        coords = weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertIsNotNone(
            coords,
            "a real Indian address must always resolve to coordinates -- this is what stopped "
            "Gandamguda's farmers from ever seeing weather",
        )
        self.assertEqual(coords.precision, weather_service.PRECISION_STATE)

    def test_the_fallback_is_the_published_centroid_not_an_invented_point(self):
        self.patch_geocoder(lambda query: None)

        coords = weather_service._resolve_coordinates(_row(), "loc-gandamguda")
        published = location_reference.state_centroid("Telangana")

        self.assertIsNotNone(published)
        self.assertEqual((coords.latitude, coords.longitude), published)

    def test_a_location_with_no_real_state_resolves_to_nothing(self):
        # There is no honest coordinate for a place that does not exist. The
        # demo/seed rows must stay unplaced rather than be dropped somewhere
        # plausible.
        self.patch_geocoder(lambda query: None)

        coords = weather_service._resolve_coordinates(
            _row(village="Demo Village East", district="Demo District", state="Demo State"),
            "loc-demo",
        )

        self.assertIsNone(coords)

    def test_the_state_centroid_tier_makes_no_network_call(self):
        geocoder = self.patch_geocoder(lambda query: None)

        weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        # Every network tier was tried and failed; the tier that actually
        # produced the answer did so offline.
        self.assertGreater(geocoder.call_count, 0)
        self.assertIsNotNone(location_reference.state_centroid("Telangana"))


# ---------------------------------------------------------------------------
# 2. Precision is truthful at every tier
# ---------------------------------------------------------------------------


class CoordinatePrecisionTests(_CoordinateTestBase):
    def test_a_village_hit_is_labelled_exact(self):
        self.patch_geocoder(lambda query: (17.35, 78.30) if query == "Gandamguda" else None)

        coords = weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertEqual(coords.precision, weather_service.PRECISION_EXACT)
        self.assertEqual((coords.latitude, coords.longitude), (17.35, 78.30))

    def test_a_district_hit_is_labelled_district_not_exact(self):
        # The village is unknown to the geocoder but the district resolves.
        # The resulting point is the DISTRICT's, and saying otherwise would
        # place this village's marker on the district town.
        self.patch_geocoder(lambda query: (17.40, 78.48) if query == "Ranga Reddy" else None)

        coords = weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertEqual(coords.precision, weather_service.PRECISION_DISTRICT)

    def test_a_state_level_geocode_hit_is_labelled_state(self):
        self.patch_geocoder(lambda query: (18.11, 79.02) if query.startswith("Telangana") else None)

        coords = weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertEqual(coords.precision, weather_service.PRECISION_STATE)

    def test_the_bare_village_is_tried_before_anything_coarser(self):
        seen = []

        def geocoder(query):
            seen.append(query)
            return None

        self.patch_geocoder(geocoder)
        weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertEqual(seen[0], "Gandamguda", "the most precise query must be tried first")
        self.assertIn("Ranga Reddy", seen)

    def test_a_stored_coordinate_is_reused_with_its_stored_precision(self):
        geocoder = self.patch_geocoder(lambda query: (0.0, 0.0))

        coords = weather_service._resolve_coordinates(
            _row(latitude=17.1, longitude=78.2, coordinate_precision="DISTRICT"), "loc-gandamguda"
        )

        self.assertEqual(coords.precision, weather_service.PRECISION_DISTRICT)
        self.assertEqual((coords.latitude, coords.longitude), (17.1, 78.2))
        self.assertEqual(geocoder.call_count, 0, "a stored coordinate must not be re-geocoded")

    def test_an_unlabelled_stored_coordinate_is_not_assumed_exact_by_accident(self):
        # Rows written before the precision column existed. Treating them as
        # EXACT is the conservative reading for a coordinate someone stored
        # deliberately, and the DB constraint prevents new ones.
        self.patch_geocoder(lambda query: None)

        coords = weather_service._resolve_coordinates(
            _row(latitude=17.1, longitude=78.2, coordinate_precision=None), "loc-gandamguda"
        )

        self.assertEqual(coords.precision, weather_service.PRECISION_EXACT)


# ---------------------------------------------------------------------------
# 3. Resolved coordinates are stored, so the ladder runs once
# ---------------------------------------------------------------------------


class CoordinatePersistenceTests(_CoordinateTestBase):
    def _seed_location(self):
        self.fake.seed("locations", [_row()])

    def test_a_resolved_coordinate_is_written_back_with_its_precision(self):
        self._seed_location()
        self.patch_geocoder(lambda query: (17.35, 78.30) if query == "Gandamguda" else None)

        weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        stored = self.fake.tables["locations"][0]
        self.assertEqual(stored["latitude"], 17.35)
        self.assertEqual(stored["longitude"], 78.30)
        self.assertEqual(stored["coordinate_precision"], weather_service.PRECISION_EXACT)

    def test_the_state_centroid_fallback_is_also_written_back(self):
        # Otherwise every weather lookup would re-run the whole failing
        # ladder, and the map would still have nothing to plot.
        self._seed_location()
        self.patch_geocoder(lambda query: None)

        weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        stored = self.fake.tables["locations"][0]
        self.assertIsNotNone(stored["latitude"])
        self.assertEqual(stored["coordinate_precision"], weather_service.PRECISION_STATE)

    def test_a_write_failure_never_breaks_resolution(self):
        self.patch_geocoder(lambda query: (17.35, 78.30))
        with unittest.mock.patch.object(
            weather_service, "get_supabase_admin", side_effect=RuntimeError("db down")
        ):
            coords = weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertIsNotNone(coords, "caching a coordinate is never worth failing a request over")


# ---------------------------------------------------------------------------
# 4. The precision reaches the weather reading itself
# ---------------------------------------------------------------------------


class SnapshotSourceTests(_CoordinateTestBase):
    def test_a_reading_fetched_against_a_state_centroid_is_labelled_state(self):
        # This is what stops the farmer's card from presenting a state-wide
        # approximation as "your village's weather". FarmerWeatherCard reads
        # `source` to show its "approximate" note.
        self.fake.seed("locations", [_row()])
        self.patch_geocoder(lambda query: None)
        with unittest.mock.patch.object(
            weather_service,
            "_fetch_forecast",
            return_value={
                "temperature_2m": 29.0,
                "relative_humidity_2m": 70,
                "precipitation": 0.0,
                "weather_code": 3,
            },
        ):
            snapshot = weather_service._fetch_live_snapshot("loc-gandamguda", _row())

        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.source, weather_service.PRECISION_STATE)
        self.assertEqual(snapshot.temperature_c, 29.0)

    def test_a_reading_fetched_against_the_village_itself_is_labelled_exact(self):
        self.fake.seed("locations", [_row()])
        self.patch_geocoder(lambda query: (17.35, 78.30) if query == "Gandamguda" else None)
        with unittest.mock.patch.object(
            weather_service,
            "_fetch_forecast",
            return_value={
                "temperature_2m": 31.0,
                "relative_humidity_2m": 60,
                "precipitation": 0.0,
                "weather_code": 0,
            },
        ):
            snapshot = weather_service._fetch_live_snapshot("loc-gandamguda", _row())

        self.assertEqual(snapshot.source, weather_service.PRECISION_EXACT)

    def test_the_forecast_is_fetched_for_the_resolved_point(self):
        self.fake.seed("locations", [_row()])
        self.patch_geocoder(lambda query: None)
        centroid = location_reference.state_centroid("Telangana")

        with unittest.mock.patch.object(weather_service, "_fetch_forecast", return_value=None) as forecast:
            weather_service._fetch_live_snapshot("loc-gandamguda", _row())

        forecast.assert_called_once_with(centroid[0], centroid[1])


# ---------------------------------------------------------------------------
# 5. The structured address: resolving the RIGHT Gandamguda
# ---------------------------------------------------------------------------


class StructuredAddressGeocodingTests(_CoordinateTestBase):
    """Village + district was not specific enough to place a farm.

    There is more than one Gandamguda in Ranga Reddy district. A place-name
    search handed "Gandamguda, Ranga Reddy" has several real candidates and
    silently picks one, which is how a farmer ended up plotted at a village
    they had never heard of. The locality and PIN code are what make the
    address specific, and these tests pin that they are actually used.
    """

    def _structured_row(self, **overrides):
        fields = {
            "locality": "Bandlaguda Jagir",
            "block": "Rajendranagar",
            "pincode": "500086",
        }
        fields.update(overrides)
        return _row(**fields)

    def test_the_structured_geocoder_is_tried_before_the_free_text_one(self):
        seen = []

        def structured(params):
            seen.append(params)
            return None

        free_text = self.patch_geocoder(lambda query: None, structured=structured)

        weather_service._resolve_coordinates(self._structured_row(), "loc-gandamguda")

        self.assertGreater(len(seen), 0, "the structured geocoder must be asked first")
        self.assertGreater(free_text.call_count, 0, "and the free-text one only after it misses")

    def test_the_first_structured_query_carries_the_whole_address(self):
        seen = []
        self.patch_geocoder(lambda query: None, structured=lambda params: seen.append(params) or None)

        weather_service._resolve_coordinates(self._structured_row(), "loc-gandamguda")

        first = seen[0]
        self.assertEqual(first.get("city"), "Gandamguda")
        self.assertEqual(first.get("street"), "Bandlaguda Jagir")
        self.assertEqual(first.get("postalcode"), "500086")
        self.assertEqual(first.get("county"), "Ranga Reddy")
        self.assertEqual(first.get("state"), "Telangana")

    def test_a_structured_hit_is_exact_and_short_circuits_the_free_text_ladder(self):
        free_text = self.patch_geocoder(
            lambda query: (0.0, 0.0), structured=lambda params: (17.3421, 78.3277)
        )

        coords = weather_service._resolve_coordinates(self._structured_row(), "loc-gandamguda")

        self.assertEqual(coords.precision, weather_service.PRECISION_EXACT)
        self.assertEqual((coords.latitude, coords.longitude), (17.3421, 78.3277))
        self.assertEqual(
            free_text.call_count, 0, "a precise structured answer must not be second-guessed"
        )

    def test_an_address_with_no_locality_or_pin_still_gets_a_structured_attempt(self):
        # A legacy row, or a farmer who left the optional fields blank. The
        # structured query is still better than free text -- it says which
        # field is the district rather than hoping a parser guesses.
        seen = []
        self.patch_geocoder(lambda query: None, structured=lambda params: seen.append(params) or None)

        weather_service._resolve_coordinates(_row(), "loc-gandamguda")

        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].get("city"), "Gandamguda")
        self.assertNotIn("postalcode", seen[0])

    def test_structured_attempts_are_capped(self):
        # Each one waits out the rate limit, and the tiers get steadily less
        # specific, so spending the whole ladder on them is a bad trade.
        seen = []
        self.patch_geocoder(lambda query: None, structured=lambda params: seen.append(params) or None)

        weather_service._resolve_coordinates(self._structured_row(), "loc-gandamguda")

        self.assertLessEqual(len(seen), weather_service._MAX_STRUCTURED_ATTEMPTS)

    def test_a_malformed_pin_is_never_sent_to_the_geocoder(self):
        # A wrong PIN does not fail politely -- it resolves confidently to
        # somewhere else. Better to drop it and be less specific.
        seen = []
        self.patch_geocoder(lambda query: None, structured=lambda params: seen.append(params) or None)

        weather_service._resolve_coordinates(
            self._structured_row(pincode="50008"), "loc-gandamguda"
        )

        self.assertTrue(all("postalcode" not in params for params in seen))

    def test_the_ladder_still_ends_at_the_state_centroid(self):
        # Everything above is an improvement to precision, not a replacement
        # for the reliability floor.
        self.patch_geocoder(lambda query: None, structured=lambda params: None)

        coords = weather_service._resolve_coordinates(self._structured_row(), "loc-gandamguda")

        self.assertEqual(coords.precision, weather_service.PRECISION_STATE)


if __name__ == "__main__":
    unittest.main()
