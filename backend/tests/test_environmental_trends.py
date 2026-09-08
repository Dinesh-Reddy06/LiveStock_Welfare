"""
Stage 6 tests: weather as OFFICIAL SURVEILLANCE CONTEXT.

The final weather rule for this project has two surfaces and only two:

  * Farmer dashboard  -> current local conditions + a livestock advisory.
    Already covered by test_weather.py.
  * Official Trends   -> environmental TRENDS across the official's
    jurisdiction, read alongside the disease/symptom/geographic trends on
    the same page. That is what this file covers.

Everything else -- report submission, vet and para-vet case pages, profile
pages, other dashboards -- shows no weather at all.

The distinction under test is not cosmetic. A current-conditions widget
answers a farmer's question ("what is it like outside right now"); an
official needs "what have conditions been doing over the same window as the
outbreak data I am looking at". The tests below therefore concentrate on the
places where an aggregation can quietly start lying:

  1. Days with no reading must be ABSENT, never zero. The report-count chart
     beside this one legitimately zero-fills; a missing thermometer reading
     is not 0 degrees.
  2. Rainfall must be the largest single reading, never a sum of readings
     that each already describe "recent rainfall" for their own location.
  3. Averages must ignore missing values rather than treat them as zero.
  4. Jurisdiction scoping must hold, exactly as it does for every other
     official read.
  5. Weather must STILL never touch triage or community risk. That
     separation is load-bearing: an outbreak signal has to come from
     reports, not from the fact that it rained.
"""
import os
import sys
import unittest
import unittest.mock
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402
from app.services import (  # noqa: E402
    geo_service,
    notification_service,
    official_service,
    surveillance_engine,
    weather_service,
)
from app.services.surveillance_engine import now_utc  # noqa: E402
from tests.fake_supabase import FakeSupabase  # noqa: E402

_PATCHED_MODULES = (
    geo_service,
    notification_service,
    official_service,
    surveillance_engine,
    weather_service,
)


def _obs(location_id, observed_at, temperature=None, humidity=None, rainfall=None, condition=None):
    """One raw `weather_observations` row, in the shape Supabase returns."""
    return {
        "id": f"obs-{location_id}-{observed_at.isoformat()}",
        "location_id": location_id,
        "observed_at": observed_at.isoformat(),
        "temperature": temperature,
        "humidity": humidity,
        "rainfall": rainfall,
        "weather_condition": condition,
    }


# ---------------------------------------------------------------------------
# 1. The pure aggregation
# ---------------------------------------------------------------------------


class SummarizeEnvironmentHistoryTests(unittest.TestCase):
    """weather_service.summarize_environment_history is deliberately pure --
    rows in, model out, no database and no network -- so the honesty rules
    can be tested directly rather than through the fetch machinery."""

    def test_no_observations_reports_no_history_rather_than_an_empty_chart(self):
        trends = weather_service.summarize_environment_history([], window_days=30)

        self.assertEqual(trends.daily, [])
        self.assertEqual(trends.observation_count, 0)
        self.assertEqual(trends.observed_location_count, 0)
        self.assertIsNotNone(
            trends.unavailable_reason,
            "an empty environmental history must say so explicitly, not render as a flat line at zero",
        )

    def test_days_without_a_reading_are_omitted_not_zero_filled(self):
        today = now_utc()
        rows = [
            _obs("loc-a", today - timedelta(days=6), temperature=30.0),
            # Nothing at all for the five days in between.
            _obs("loc-a", today, temperature=32.0),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual(
            len(trends.daily),
            2,
            "a day with no reading must be absent from the series -- emitting it as 0 would put "
            "invented weather on a surveillance screen",
        )
        self.assertEqual([d.date for d in trends.daily], sorted(d.date for d in trends.daily))

    def test_rainfall_is_the_largest_reading_not_a_sum(self):
        today = now_utc()
        rows = [
            _obs("loc-a", today, rainfall=4.0),
            _obs("loc-b", today, rainfall=6.0),
            _obs("loc-c", today, rainfall=5.0),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual(len(trends.daily), 1)
        self.assertEqual(
            trends.daily[0].max_rainfall_mm,
            6.0,
            "each observation already carries recent rainfall for its own location; summing them "
            "would invent a 15mm total nobody measured",
        )

    def test_averages_ignore_missing_readings_instead_of_counting_them_as_zero(self):
        today = now_utc()
        rows = [
            _obs("loc-a", today, temperature=30.0, humidity=None),
            _obs("loc-b", today, temperature=None, humidity=70.0),
            _obs("loc-c", today, temperature=20.0, humidity=None),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)
        day = trends.daily[0]

        # Mean of 30 and 20 -- not of 30, 20 and a phantom 0.
        self.assertEqual(day.avg_temperature_c, 25.0)
        self.assertEqual(day.min_temperature_c, 20.0)
        self.assertEqual(day.max_temperature_c, 30.0)
        self.assertEqual(day.avg_humidity_percent, 70.0)
        self.assertEqual(day.observation_count, 3)
        self.assertEqual(day.location_count, 3)

    def test_numeric_strings_from_supabase_are_parsed_not_dropped(self):
        # Supabase returns `numeric` columns as strings often enough that the
        # aggregation has to cope; a dropped reading would silently thin the
        # evidence an official is reading.
        today = now_utc()
        rows = [_obs("loc-a", today, temperature="31.5", humidity="82", rainfall="0.0")]

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual(trends.daily[0].avg_temperature_c, 31.5)
        self.assertEqual(trends.daily[0].avg_humidity_percent, 82.0)

    def test_unparseable_rows_are_skipped_without_breaking_the_series(self):
        today = now_utc()
        rows = [
            {"location_id": "loc-a", "observed_at": "not-a-timestamp", "temperature": 30.0},
            {"location_id": "loc-a", "temperature": 30.0},  # no observed_at at all
            _obs("loc-a", today, temperature=28.0),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual(trends.observation_count, 1)
        self.assertEqual(trends.daily[0].avg_temperature_c, 28.0)

    def test_condition_mix_counts_real_observations(self):
        today = now_utc()
        rows = [
            _obs("loc-a", today, condition="Overcast"),
            _obs("loc-b", today, condition="Overcast"),
            _obs("loc-c", today, condition="Light rain"),
            _obs("loc-d", today, condition=None),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)
        mix = {c.condition: c.count for c in trends.condition_distribution}

        self.assertEqual(mix, {"Overcast": 2, "Light rain": 1})

    def test_condition_mix_is_capped_so_the_tail_does_not_become_noise(self):
        today = now_utc()
        rows = [
            _obs(f"loc-{i}", today, condition=f"Condition {i}")
            for i in range(weather_service.ENVIRONMENT_CONDITION_LIMIT + 4)
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual(len(trends.condition_distribution), weather_service.ENVIRONMENT_CONDITION_LIMIT)


# ---------------------------------------------------------------------------
# 2. Risk prevalence -- the same thresholds, aggregated
# ---------------------------------------------------------------------------


class EnvironmentalRiskTrendTests(unittest.TestCase):
    def test_a_risk_reports_distinct_days_and_locations_not_raw_observations(self):
        # Same shape of mistake the community surveillance engine exists to
        # avoid: counting observations rather than independent units would
        # make one busy location look like a widespread condition.
        today = now_utc()
        rows = [
            _obs("loc-a", today, temperature=36.0),
            _obs("loc-a", today.replace(hour=1), temperature=37.0),
            _obs("loc-a", today.replace(hour=2), temperature=38.0),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)
        heat = next(r for r in trends.risk_trends if r.code == "HEAT_STRESS")

        self.assertEqual(heat.days_present, 1, "three readings on one day is one day of heat, not three")
        self.assertEqual(heat.location_count, 1)

    def test_risks_are_ordered_by_persistence_then_spread(self):
        today = now_utc()
        rows = []
        # Heat on four separate days at one location.
        for day in range(4):
            rows.append(_obs("loc-a", today - timedelta(days=day), temperature=36.0))
        # Cold on one day, at two locations.
        rows.append(_obs("loc-b", today, temperature=5.0))
        rows.append(_obs("loc-c", today, temperature=4.0))

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual([r.code for r in trends.risk_trends], ["HEAT_STRESS", "COLD_STRESS_RESPIRATORY"])
        self.assertEqual(trends.risk_trends[0].days_present, 4)
        self.assertEqual(trends.risk_trends[1].location_count, 2)

    def test_risk_window_edges_are_reported(self):
        today = now_utc()
        rows = [
            _obs("loc-a", today - timedelta(days=3), temperature=36.0),
            _obs("loc-a", today, temperature=36.0),
        ]

        trends = weather_service.summarize_environment_history(rows, window_days=30)
        heat = trends.risk_trends[0]

        self.assertEqual(heat.first_seen, (today - timedelta(days=3)).date().isoformat())
        self.assertEqual(heat.last_seen, today.date().isoformat())

    def test_unremarkable_conditions_produce_no_risks_rather_than_padding(self):
        today = now_utc()
        rows = [_obs("loc-a", today, temperature=24.0, humidity=55.0, rainfall=0.0)]

        trends = weather_service.summarize_environment_history(rows, window_days=30)

        self.assertEqual(trends.risk_trends, [])
        self.assertIsNone(trends.unavailable_reason, "we have data; there is simply nothing notable in it")

    def test_official_risk_prevalence_uses_the_same_thresholds_as_the_farmer_advisory(self):
        # One rule set, two presentations. If these ever drift apart, an
        # official and a farmer in the same village would be told different
        # things about the same weather.
        today = now_utc()
        snapshot = weather_service.WeatherSnapshot(
            location_id="loc-a",
            temperature_c=weather_service.VECTOR_ACTIVITY_TEMP_C,
            humidity_percent=weather_service.VECTOR_ACTIVITY_HUMIDITY_PERCENT,
            rainfall_mm=0.0,
            observed_at=today,
        )
        farmer_codes = {r.code for r in weather_service._health_risks_for(snapshot)}

        trends = weather_service.summarize_environment_history(
            [
                _obs(
                    "loc-a",
                    today,
                    temperature=weather_service.VECTOR_ACTIVITY_TEMP_C,
                    humidity=weather_service.VECTOR_ACTIVITY_HUMIDITY_PERCENT,
                    rainfall=0.0,
                )
            ],
            window_days=30,
        )

        self.assertEqual({r.code for r in trends.risk_trends}, farmer_codes)
        self.assertIn("VECTOR_ACTIVITY", farmer_codes)


# ---------------------------------------------------------------------------
# 3. The endpoint: scoping, window, and cost
# ---------------------------------------------------------------------------


class EnvironmentalTrendsServiceTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        for module in _PATCHED_MODULES:
            patcher = unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

        self.fake.seed(
            "locations",
            [
                {"id": "loc-a", "village": "Alpha", "block": None, "district": "Nellore", "state": "Andhra Pradesh"},
                {"id": "loc-b", "village": "Beta", "block": None, "district": "Nellore", "state": "Andhra Pradesh"},
                {"id": "loc-x", "village": "Xi", "block": None, "district": "Guntur", "state": "Andhra Pradesh"},
            ],
        )
        self.fake.seed(
            "official_jurisdictions",
            [{"id": "j1", "official_id": "official-nellore", "district": "Nellore"}],
        )

        today = now_utc()
        self.fake.seed(
            "weather_observations",
            [
                _obs("loc-a", today, temperature=36.0, humidity=60.0, rainfall=0.0, condition="Clear sky"),
                _obs("loc-b", today, temperature=34.0, humidity=62.0, rainfall=0.0, condition="Clear sky"),
                # Guntur -- outside the Nellore official's jurisdiction.
                _obs("loc-x", today, temperature=9.0, humidity=90.0, rainfall=12.0, condition="Heavy rain"),
            ],
        )

    def test_a_scoped_official_sees_only_their_own_jurisdictions_observations(self):
        trends = official_service.get_environmental_trends("official-nellore")

        self.assertEqual(trends.observation_count, 2)
        self.assertEqual(trends.observed_location_count, 2)
        codes = {r.code for r in trends.risk_trends}
        self.assertIn("HEAT_STRESS", codes)
        self.assertNotIn(
            "WET_GROUND_FOOT_HEALTH",
            codes,
            "Guntur's heavy rain must not appear in a Nellore official's environmental context",
        )

    def test_an_unscoped_official_still_sees_everything(self):
        trends = official_service.get_environmental_trends("official-with-no-jurisdiction")

        self.assertEqual(trends.observation_count, 3)
        self.assertIsNone(
            trends.jurisdiction_location_count,
            "an unscoped official has no jurisdiction denominator to report coverage against",
        )

    def test_coverage_is_reported_against_the_jurisdiction_size(self):
        trends = official_service.get_environmental_trends("official-nellore")

        # Two locations in Nellore, both observed.
        self.assertEqual(trends.jurisdiction_location_count, 2)
        self.assertEqual(trends.observed_location_count, 2)

    def test_thin_coverage_is_visible_rather_than_hidden(self):
        # A third Nellore location with no observations at all: the official
        # should be able to see that a third of their area is unmeasured.
        self.fake.seed(
            "locations",
            [{"id": "loc-c", "village": "Gamma", "block": None, "district": "Nellore", "state": "Andhra Pradesh"}],
        )

        trends = official_service.get_environmental_trends("official-nellore")

        self.assertEqual(trends.jurisdiction_location_count, 3)
        self.assertEqual(trends.observed_location_count, 2)

    def test_observations_older_than_the_window_are_excluded(self):
        old = now_utc() - timedelta(days=official_service.ENVIRONMENT_LOOKBACK_DAYS + 5)
        self.fake.seed("weather_observations", [_obs("loc-a", old, temperature=41.0)])

        trends = official_service.get_environmental_trends("official-nellore")

        self.assertEqual(trends.observation_count, 2, "an out-of-window reading must not enter the trend")
        self.assertTrue(all(d.max_temperature_c != 41.0 for d in trends.daily))

    def test_the_environment_window_matches_the_disease_trend_window(self):
        # The whole point of this card is reading it against the charts above
        # it. Two windows would make that comparison quietly wrong.
        self.assertEqual(official_service.ENVIRONMENT_LOOKBACK_DAYS, official_service.TRENDS_LOOKBACK_DAYS)

    def test_it_costs_one_query_against_weather_observations(self):
        official_service.get_environmental_trends("official-nellore")
        self.fake.reset_query_log()

        official_service.get_environmental_trends("official-nellore")

        self.assertEqual(
            self.fake.queries_against("weather_observations"),
            1,
            "environmental trends must be one scoped read, not a per-location fan-out",
        )
        self.assertEqual(
            self.fake.queries_against("official_jurisdictions"),
            0,
            "the jurisdiction lookup is cached like every other official endpoint",
        )

    def test_an_official_with_an_empty_jurisdiction_sees_nothing_not_everything(self):
        self.fake.seed(
            "official_jurisdictions",
            [{"id": "j2", "official_id": "official-empty", "district": "Nowhere"}],
        )

        trends = official_service.get_environmental_trends("official-empty")

        self.assertEqual(trends.observation_count, 0)
        self.assertIsNotNone(trends.unavailable_reason)

    def test_it_makes_no_external_weather_call(self):
        # This endpoint reads stored observations only. Nothing here can be
        # delayed by a slow or unreachable provider.
        with unittest.mock.patch.object(
            weather_service, "_http_get_json", side_effect=AssertionError("no external call may be made")
        ):
            trends = official_service.get_environmental_trends("official-nellore")

        self.assertEqual(trends.observation_count, 2)


# ---------------------------------------------------------------------------
# 4. The separation that must survive all of the above
# ---------------------------------------------------------------------------


class WeatherNeverFeedsSurveillanceTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        for module in _PATCHED_MODULES:
            patcher = unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

    def test_extreme_weather_does_not_create_or_change_a_community_alert(self):
        # Conditions bad enough to raise every single weather health risk,
        # at a location with ONE household reporting. The community engine
        # must be completely unmoved: an outbreak signal comes from
        # independent reporters, never from the weather.
        self.fake.seed(
            "locations",
            [{"id": "loc-a", "village": "Alpha", "block": None, "district": "Nellore", "state": "Andhra Pradesh"}],
        )
        today = now_utc()
        self.fake.seed(
            "weather_observations",
            [_obs("loc-a", today, temperature=38.0, humidity=95.0, rainfall=25.0, condition="Heavy rain")],
        )
        # `_created_dt` is what the engine windows on; it is normally derived
        # in _fetch_reports_by_location. Set here so this test exercises the
        # assessment itself rather than the fetch.
        reports = [
            {
                "id": f"r-{i}",
                "location_id": "loc-a",
                "reporter_id": "farmer-1",
                "status": "UNDER_REVIEW",
                "triage_level": "URGENT",
                "animal_type": "CATTLE",
                "affected_count": 3,
                "death_count": 1,
                "symptom_codes": ["FEVER"],
                "created_at": today.isoformat(),
                "_created_dt": today,
            }
            for i in range(3)
        ]

        trends = weather_service.summarize_environment_history(
            self.fake.tables["weather_observations"], window_days=30
        )
        self.assertGreater(len(trends.risk_trends), 0, "the weather really is extreme")

        _evidence, score, _signals = surveillance_engine.assess_location("loc-a", reports)

        self.assertEqual(
            score,
            0.0,
            "one household reporting stays a single-household signal no matter what the weather does",
        )


if __name__ == "__main__":
    unittest.main()
