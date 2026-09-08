"""
Tests for Phase 7: Weather & Environmental Intelligence.

Four things are under test here, matching the phase's own stated risks:

1. weather_service's cache/fallback/degrade-gracefully behaviour in
   isolation (no real network call is ever made -- `_http_get_json` is
   monkeypatched, the same way `get_supabase_admin` is elsewhere in this
   test suite) -- including the Phase 7 polish's progressive geocoding
   fallback (village -> village+district/state/country -> district+
   state/country) and its India-preferring result selection.
2. That the two report-/alert-level weather endpoints add ZERO new
   authorization logic -- they compose with the already-tested
   `get_report_detail` / `get_alert_detail` functions exactly as
   routers/health_reports.py and routers/official.py do, so an
   unauthorized caller is denied before weather_service is ever reached.
3. The Farmer Dashboard weather endpoint (Phase 7 polish): it must use the
   caller's OWN saved/default profile location, and must degrade to a
   plain "no saved location" message -- never touching weather_service at
   all -- when none is set.
4. The "smarter incident location" independence rule: submitting a health
   report from a location other than the farmer's saved profile location
   must never overwrite that profile, and existing downstream geographic
   scoping (Phase 6's official jurisdiction filtering) must follow the
   report's own location_id, not the farmer's saved one.

As elsewhere in this suite, `fastapi`/`supabase` aren't installed in this
sandbox (no network egress), so these are service-layer tests against the
in-memory FakeSupabase -- they exercise the real production functions the
routers call, just not the HTTP layer itself.
"""
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.health_report import HealthReportCreate  # noqa: E402
from app.models.weather import EnvironmentalAdvisory, WeatherContext, WeatherSnapshot  # noqa: E402
from app.services import (  # noqa: E402
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    media_service,
    official_service,
    profile_service,
    surveillance_engine,
    weather_service,
)
from app.services.health_report_service import HealthReportError  # noqa: E402
from app.services.official_service import OfficialError  # noqa: E402

# Same gotcha noted throughout this suite: each service module bound its own
# local `get_supabase_admin` at import time, so every module a test's calls
# can transitively reach must be patched, not just the module under test.
# diagnostic_service/escalation_service are included because
# health_report_service.build_report_detail (MAJOR PHASE 1) now always
# queries both to populate HealthReportDetail.diagnostic_referrals/escalations.
_MODULES_USING_SUPABASE_ADMIN = [
    weather_service,
    health_report_service,
    official_service,
    surveillance_engine,
    geo_service,
    media_service,
    profile_service,
    diagnostic_service,
    escalation_service,
]

LOC_HOME = "loc-home"
LOC_FAR = "loc-far"


def _iso(dt: datetime) -> str:
    return dt.isoformat()


class _WeatherTestBase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        # Nominatim's usage policy asks for a second between calls, and the
        # production code honours it by sleeping. That is correct against a
        # real server and pure dead time against a stubbed one -- it turned
        # this suite from half a second into nearly twenty. Zeroed here only;
        # the real interval is exercised by nothing that talks to a network.
        self._patches.append(
            unittest.mock.patch.object(weather_service, "_NOMINATIM_MIN_INTERVAL_SECONDS", 0)
        )
        for patch in self._patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in self._patches])

    def _seed_location(self, location_id, district, with_coords=False):
        row = {
            "id": location_id,
            "village": f"Village-{location_id}",
            "block": None,
            "district": district,
            "state": "Test State",
        }
        if with_coords:
            row["latitude"] = 17.0
            row["longitude"] = 78.0
        self.fake.seed("locations", [row])

    def _seed_observation(self, location_id, observed_at, temperature=28.0, humidity=50.0, rainfall=0.0):
        self.fake.seed(
            "weather_observations",
            [
                {
                    "id": f"obs-{location_id}-{observed_at.timestamp()}",
                    "location_id": location_id,
                    "observed_at": _iso(observed_at),
                    "temperature": temperature,
                    "humidity": humidity,
                    "rainfall": rainfall,
                    "weather_condition": "Clear sky",
                }
            ],
        )


# ---------------------------------------------------------------------------
# 1. Cache / live-fetch / graceful-degradation behaviour
# ---------------------------------------------------------------------------


class WeatherCacheTestCase(_WeatherTestBase):
    def test_fresh_cache_hit_never_calls_the_network(self):
        self._seed_location(LOC_HOME, "Home District")
        self._seed_observation(LOC_HOME, weather_service.now_utc() - timedelta(minutes=5), temperature=31.5)

        with unittest.mock.patch.object(
            weather_service, "_http_get_json", side_effect=AssertionError("must not call the network on a cache hit")
        ):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertIsNotNone(ctx.weather)
        self.assertEqual(ctx.weather.temperature_c, 31.5)
        self.assertIsNone(ctx.unavailable_reason)

    def test_stale_cache_triggers_live_fetch_and_persists_new_row(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        self._seed_observation(LOC_HOME, weather_service.now_utc() - timedelta(hours=3), temperature=20.0)

        def fake_http_get_json(url, params, **_kwargs):
            self.assertEqual(url, weather_service.FORECAST_URL)  # coords present -> no geocode call needed
            return {
                "current": {
                    "temperature_2m": 36.2,
                    "relative_humidity_2m": 40,
                    "precipitation": 0.0,
                    "weather_code": 0,
                }
            }

        with unittest.mock.patch.object(weather_service, "_http_get_json", side_effect=fake_http_get_json):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertEqual(ctx.weather.temperature_c, 36.2)
        self.assertEqual(ctx.weather.weather_condition, "Clear sky")
        self.assertIsNone(ctx.unavailable_reason)
        # A genuine new reading was cached, not just returned in-memory.
        self.assertEqual(len(self.fake.tables["weather_observations"]), 2)

    def test_live_fetch_failure_falls_back_to_stale_reading_not_nothing(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        stale_time = weather_service.now_utc() - timedelta(hours=5)
        self._seed_observation(LOC_HOME, stale_time, temperature=24.0)

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        # Still a real, previously-observed reading -- never fabricated --
        # and NOT reported as unavailable, since we do have something honest
        # to show (with its own observed_at so the frontend can label it).
        self.assertIsNotNone(ctx.weather)
        self.assertEqual(ctx.weather.temperature_c, 24.0)
        self.assertIsNone(ctx.unavailable_reason)

    def test_no_cache_and_live_fetch_failure_is_a_plain_unavailable(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        # No weather_observations row seeded at all.

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertIsNone(ctx.weather)
        self.assertEqual(ctx.advisories, [])
        self.assertEqual(ctx.unavailable_reason, weather_service.UNAVAILABLE_MESSAGE)

    # -----------------------------------------------------------------
    # PHASE 1 (item 5): required exact -> district -> state/regional ->
    # genuine-unavailable fallback chain. The tests above already cover
    # "exact" (fresh cache, live fetch, stale-cache) and the final
    # "genuinely unavailable" rung; these cover the two new rungs in
    # between -- borrowing a real, recent reading from another location in
    # the same district, then the same state, only once this exact
    # location has no reading of its own at all.
    # -----------------------------------------------------------------

    def test_district_level_fallback_borrows_a_nearby_reading(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        # A different village, same district, with its own real, fresh
        # reading -- LOC_HOME itself has never been fetched or cached.
        self._seed_location("loc-neighbor", "Home District", with_coords=True)
        self._seed_observation("loc-neighbor", weather_service.now_utc() - timedelta(minutes=5), temperature=33.0)

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertIsNotNone(ctx.weather)
        self.assertIsNone(ctx.unavailable_reason)
        self.assertEqual(ctx.weather.temperature_c, 33.0)
        self.assertEqual(ctx.weather.source, "DISTRICT")
        # Reported as weather "for" the location that was actually asked
        # about, not the neighbor it was borrowed from.
        self.assertEqual(ctx.weather.location_id, LOC_HOME)

    def test_district_fallback_prefers_the_freshest_neighbor(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        self._seed_location("loc-old", "Home District", with_coords=True)
        self._seed_location("loc-new", "Home District", with_coords=True)
        self._seed_observation("loc-old", weather_service.now_utc() - timedelta(hours=3), temperature=20.0)
        self._seed_observation("loc-new", weather_service.now_utc() - timedelta(minutes=10), temperature=34.0)

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertEqual(ctx.weather.temperature_c, 34.0)
        self.assertEqual(ctx.weather.source, "DISTRICT")

    def test_own_exact_stale_reading_still_wins_over_a_fresher_neighbor(self):
        # Exact data always wins over borrowed data, however old -- it's
        # still honestly this location's own reading (see
        # test_live_fetch_failure_falls_back_to_stale_reading_not_nothing
        # above for the equivalent single-location case).
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        self._seed_location("loc-neighbor", "Home District", with_coords=True)
        self._seed_observation(LOC_HOME, weather_service.now_utc() - timedelta(hours=6), temperature=22.0)
        self._seed_observation("loc-neighbor", weather_service.now_utc() - timedelta(minutes=5), temperature=33.0)

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertEqual(ctx.weather.temperature_c, 22.0)
        self.assertEqual(ctx.weather.source, "EXACT")

    def test_state_level_fallback_used_only_when_district_has_nothing(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        # No other location in "Home District" has ever been observed, but
        # a different district in the same state ("Test State", the default
        # _seed_location state) does.
        self._seed_location("loc-other-district", "Other District", with_coords=True)
        self._seed_observation("loc-other-district", weather_service.now_utc() - timedelta(minutes=15), temperature=29.0)

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertIsNotNone(ctx.weather)
        self.assertEqual(ctx.weather.temperature_c, 29.0)
        self.assertEqual(ctx.weather.source, "STATE")
        self.assertEqual(ctx.weather.location_id, LOC_HOME)

    def test_district_fallback_is_preferred_over_state_fallback(self):
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        self._seed_location("loc-same-district", "Home District", with_coords=True)
        self._seed_location("loc-other-district", "Other District", with_coords=True)
        self._seed_observation("loc-same-district", weather_service.now_utc() - timedelta(minutes=20), temperature=31.0)
        self._seed_observation("loc-other-district", weather_service.now_utc() - timedelta(minutes=1), temperature=40.0)

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        # District tier wins even though the state-tier reading is fresher --
        # district is a closer, more relevant approximation than state.
        self.assertEqual(ctx.weather.temperature_c, 31.0)
        self.assertEqual(ctx.weather.source, "DISTRICT")

    def test_no_reading_anywhere_at_all_is_still_a_plain_unavailable(self):
        # Nobody, anywhere, has ever had a reading -- the required chain's
        # genuine last resort still applies (same assertion as
        # test_no_cache_and_live_fetch_failure_is_a_plain_unavailable, with
        # an explicit district-fallback attempt in between that also comes
        # up empty).
        self._seed_location(LOC_HOME, "Home District", with_coords=True)
        self._seed_location("loc-neighbor", "Home District", with_coords=True)
        # loc-neighbor exists but was never observed either.

        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_HOME)

        self.assertIsNone(ctx.weather)
        self.assertEqual(ctx.unavailable_reason, weather_service.UNAVAILABLE_MESSAGE)

    def test_unknown_location_id_degrades_to_unavailable_not_an_exception(self):
        # No location row at all -- e.g. a stale/bad id. get_weather_context
        # must never raise regardless of what goes wrong underneath it.
        ctx = weather_service.get_weather_context("does-not-exist")
        self.assertIsNone(ctx.weather)
        self.assertEqual(ctx.unavailable_reason, weather_service.UNAVAILABLE_MESSAGE)

    def test_geocoding_fallback_used_when_coordinates_are_missing(self):
        # Matches Phase 6's own finding: lat/long usually aren't populated,
        # so the village/district/state text must drive a geocode lookup.
        self._seed_location(LOC_FAR, "Far District", with_coords=False)

        calls = []

        def fake_http_get_json(url, params, **_kwargs):
            # Nominatim (the structured tier) is not stubbed here, so it
            # misses and the free-text ladder under test is reached.
            calls.append((url, params.get("name")))
            if url == weather_service.GEOCODING_URL:
                # Tier 1 (bare village name) resolves immediately -- the
                # progressive fallback only needs to go further when the
                # more specific tier fails, which is covered by its own
                # test below.
                self.assertEqual(params["name"], "Village-loc-far")
                return {"results": [{"latitude": 10.0, "longitude": 20.0, "country_code": "IN"}]}
            if url == weather_service.FORECAST_URL:
                return {
                    "current": {
                        "temperature_2m": 27.0,
                        "relative_humidity_2m": 60,
                        "precipitation": 1.0,
                        "weather_code": 61,
                    }
                }
            return None

        with unittest.mock.patch.object(weather_service, "_http_get_json", side_effect=fake_http_get_json):
            ctx = weather_service.get_weather_context(LOC_FAR)

        # The structured geocoder is asked FIRST -- that is what makes an
        # ambiguous village name resolve to the right place -- and only when
        # it misses does the free-text provider get a turn.
        self.assertEqual(
            [c[0] for c in calls],
            [
                weather_service.NOMINATIM_URL,
                weather_service.GEOCODING_URL,
                weather_service.FORECAST_URL,
            ],
        )
        self.assertEqual(ctx.weather.temperature_c, 27.0)
        self.assertEqual(ctx.weather.weather_condition, "Light rain")

    def test_geocoding_falls_back_to_district_when_village_is_not_geocodable(self):
        # The realistic failure mode this polish fixes: a small/rural
        # village isn't in the geocoding database on its own (tiers 1 and
        # 2 both come back empty), but its district -- a larger, indexed
        # administrative area -- resolves fine (tier 3).
        self._seed_location(LOC_FAR, "Far District", with_coords=False)
        queries_tried: list[str] = []

        def fake_http_get_json(url, params, **_kwargs):
            if url == weather_service.GEOCODING_URL:
                queries_tried.append(params["name"])
                if params["name"] == "Far District, Test State, India":
                    return {"results": [{"latitude": 11.0, "longitude": 21.0, "country_code": "IN"}]}
                return {"results": []}
            if url == weather_service.FORECAST_URL:
                return {
                    "current": {
                        "temperature_2m": 22.0,
                        "relative_humidity_2m": 55,
                        "precipitation": 0.0,
                        "weather_code": 2,
                    }
                }
            return None

        with unittest.mock.patch.object(weather_service, "_http_get_json", side_effect=fake_http_get_json):
            ctx = weather_service.get_weather_context(LOC_FAR)

        # Every tier up to the one that resolved was tried, in the documented
        # progressive order. The bare district name sits between the
        # village-qualified query and the fully-qualified district one
        # because many Indian districts are named after their headquarters
        # town, which a place-name geocoder indexes even when the district
        # itself is not.
        self.assertEqual(
            queries_tried,
            [
                "Village-loc-far",
                "Village-loc-far, Far District, Test State, India",
                "Far District",
                "Far District, Test State, India",
            ],
        )
        self.assertEqual(ctx.weather.temperature_c, 22.0)
        self.assertIsNone(ctx.unavailable_reason)
        # The village itself never resolved, so this reading is the
        # DISTRICT's -- and must say so rather than pose as this village's
        # own weather.
        self.assertEqual(ctx.weather.source, weather_service.PRECISION_DISTRICT)

    def test_geocoding_prefers_an_india_result_over_an_ambiguous_match(self):
        # A bare village/town name can collide with a same-named place in
        # another country -- the fix must prefer an India match rather than
        # just taking whichever result the provider lists first.
        self._seed_location(LOC_FAR, "Far District", with_coords=False)

        def fake_http_get_json(url, params, **_kwargs):
            if url == weather_service.GEOCODING_URL:
                return {
                    "results": [
                        {"latitude": 51.0, "longitude": -1.0, "country_code": "GB"},  # listed first, wrong country
                        {"latitude": 15.0, "longitude": 78.0, "country_code": "IN"},  # the real match
                    ]
                }
            if url == weather_service.FORECAST_URL:
                self.assertEqual(params["latitude"], 15.0)  # confirms the IN result was the one actually used
                return {
                    "current": {
                        "temperature_2m": 30.0,
                        "relative_humidity_2m": 45,
                        "precipitation": 0.0,
                        "weather_code": 1,
                    }
                }
            return None

        with unittest.mock.patch.object(weather_service, "_http_get_json", side_effect=fake_http_get_json):
            ctx = weather_service.get_weather_context(LOC_FAR)

        self.assertEqual(ctx.weather.temperature_c, 30.0)

    def test_geocoding_failure_with_no_cache_degrades_gracefully(self):
        self._seed_location(LOC_FAR, "Far District", with_coords=False)
        with unittest.mock.patch.object(weather_service, "_http_get_json", return_value=None):
            ctx = weather_service.get_weather_context(LOC_FAR)
        self.assertIsNone(ctx.weather)
        self.assertEqual(ctx.unavailable_reason, weather_service.UNAVAILABLE_MESSAGE)


class AdvisoryThresholdTestCase(unittest.TestCase):
    def _snapshot(self, **overrides):
        base = dict(
            location_id=LOC_HOME,
            temperature_c=25.0,
            humidity_percent=50.0,
            rainfall_mm=0.0,
            weather_condition="Clear sky",
            observed_at=datetime.now(timezone.utc),
        )
        base.update(overrides)
        return WeatherSnapshot(**base)

    def test_no_advisories_under_every_threshold(self):
        self.assertEqual(weather_service._advisories_for(self._snapshot()), [])

    def test_heat_stress_advisory_at_or_above_threshold(self):
        advisories = weather_service._advisories_for(self._snapshot(temperature_c=35.0))
        self.assertEqual([a.code for a in advisories], ["HEAT_STRESS"])

    def test_high_humidity_advisory_at_or_above_threshold(self):
        advisories = weather_service._advisories_for(self._snapshot(humidity_percent=80.0))
        self.assertEqual([a.code for a in advisories], ["HIGH_HUMIDITY"])

    def test_heavy_rainfall_advisory_at_or_above_threshold(self):
        advisories = weather_service._advisories_for(self._snapshot(rainfall_mm=4.0))
        self.assertEqual([a.code for a in advisories], ["HEAVY_RAINFALL"])

    def test_multiple_advisories_can_combine(self):
        advisories = weather_service._advisories_for(
            self._snapshot(temperature_c=40.0, humidity_percent=90.0, rainfall_mm=10.0)
        )
        self.assertEqual({a.code for a in advisories}, {"HEAT_STRESS", "HIGH_HUMIDITY", "HEAVY_RAINFALL"})
        # Every advisory is explainable and explicitly non-diagnostic in
        # tone -- a cheap guard against someone later slipping disease
        # language in here.
        for advisory in advisories:
            self.assertIsInstance(advisory, EnvironmentalAdvisory)
            for word in ("diagnos", "disease", "infect"):
                self.assertNotIn(word, advisory.message.lower())


# ---------------------------------------------------------------------------
# 2. Endpoint composition: weather endpoints add no new authorization
# ---------------------------------------------------------------------------


class WeatherEndpointAuthorizationTestCase(_WeatherTestBase):
    """Mirrors exactly what routers/health_reports.py and routers/official.py
    do: call the existing, already-authorized detail function first, and
    only reach weather_service with a location_id once that succeeds. These
    tests prove an unauthorized caller is stopped before weather_service is
    ever touched, and an authorized caller gets weather for the RIGHT
    location -- without re-implementing any access-control logic here."""

    def setUp(self):
        super().setUp()
        self._seed_location(LOC_HOME, "Home District")
        self.fake.seed(
            "profiles",
            [
                {"id": "farmer-a", "full_name": "Farmer A", "role": "FARMER",
                 "preferred_language": "en", "location_id": LOC_HOME, "phone_number": None},
                {"id": "farmer-b", "full_name": "Farmer B", "role": "FARMER",
                 "preferred_language": "en", "location_id": LOC_HOME, "phone_number": None},
            ],
        )
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": "report-1", "reporter_id": "farmer-a", "animal_id": None, "herd_id": None,
                    "location_id": LOC_HOME, "animal_type": "CATTLE", "affected_count": 1, "death_count": 0,
                    "symptoms_started_at": None, "condition_trend": None, "description": None,
                    "triage_level": "LOW", "risk_score": 5.0, "status": "NEW", "assigned_vet_id": None,
                    "created_at": "2026-08-01T00:00:00+00:00", "updated_at": "2026-08-01T00:00:00+00:00",
                }
            ],
        )

    def test_report_weather_denied_before_weather_service_is_reached(self):
        with unittest.mock.patch.object(weather_service, "get_weather_context") as mocked:
            with self.assertRaises(HealthReportError) as ctx:
                detail = health_report_service.get_report_detail(
                    "report-1", viewer_role="FARMER", viewer_user_id="farmer-b"
                )
                weather_service.get_weather_context(detail.location.id)  # unreachable
            self.assertEqual(ctx.exception.status_code, 404)
            mocked.assert_not_called()

    def test_report_weather_returned_for_authorized_owner(self):
        self._seed_observation(LOC_HOME, weather_service.now_utc(), temperature=29.0)
        detail = health_report_service.get_report_detail("report-1", viewer_role="FARMER", viewer_user_id="farmer-a")
        weather_ctx = weather_service.get_weather_context(detail.location.id)
        self.assertEqual(weather_ctx.location_id, LOC_HOME)
        self.assertEqual(weather_ctx.weather.temperature_c, 29.0)

    def test_alert_weather_denied_outside_jurisdiction_before_weather_service_is_reached(self):
        self._seed_location(LOC_FAR, "Far District")
        self.fake.seed(
            "alerts",
            [
                {
                    "id": "alert-1", "location_id": LOC_FAR, "alert_type": "MORTALITY_SPIKE",
                    "risk_level": "HIGH", "risk_score": 80.0, "status": "ACTIVE", "description": "test",
                    "signals": [], "report_count": 3,
                    "created_at": "2026-08-01T00:00:00+00:00", "updated_at": "2026-08-01T00:00:00+00:00",
                }
            ],
        )
        geo_service.set_official_districts("official-1", ["Home District"])  # NOT Far District

        with unittest.mock.patch.object(weather_service, "get_weather_context") as mocked:
            with self.assertRaises(OfficialError) as ctx:
                detail = official_service.get_alert_detail("official-1", "alert-1")
                weather_service.get_weather_context(detail.location.id)  # unreachable
            self.assertEqual(ctx.exception.status_code, 404)
            mocked.assert_not_called()

    def test_alert_weather_returned_for_official_inside_jurisdiction(self):
        self.fake.seed(
            "alerts",
            [
                {
                    "id": "alert-2", "location_id": LOC_HOME, "alert_type": "MORTALITY_SPIKE",
                    "risk_level": "HIGH", "risk_score": 80.0, "status": "ACTIVE", "description": "test",
                    "signals": [], "report_count": 3,
                    "created_at": "2026-08-01T00:00:00+00:00", "updated_at": "2026-08-01T00:00:00+00:00",
                }
            ],
        )
        geo_service.set_official_districts("official-2", ["Home District"])
        self._seed_observation(LOC_HOME, weather_service.now_utc(), temperature=33.0)

        detail = official_service.get_alert_detail("official-2", "alert-2")
        weather_ctx = weather_service.get_weather_context(detail.location.id)
        self.assertEqual(weather_ctx.weather.temperature_c, 33.0)


# ---------------------------------------------------------------------------
# 3. Farmer Dashboard weather (Phase 7 polish, item 3)
# ---------------------------------------------------------------------------

_NO_SAVED_LOCATION_MESSAGE = "Set a saved location on your profile to see local weather here."


def _dashboard_weather_for(profile) -> WeatherContext:
    """Line-for-line mirror of routers/profiles.py's GET /profiles/me/weather
    body. That router module can't be imported here -- like every router in
    this backend, it imports `fastapi`, which isn't installed in this
    sandbox (no network egress; see this file's own module docstring) -- so
    this exercises the identical two-branch logic the route runs, the same
    way WeatherEndpointAuthorizationTestCase above mirrors the other two
    weather endpoints without importing their routers either."""
    location_id = profile.location_id
    if not location_id:
        return WeatherContext(
            location_id="", weather=None, advisories=[], unavailable_reason=_NO_SAVED_LOCATION_MESSAGE
        )
    return weather_service.get_weather_context(location_id)


class FarmerDashboardWeatherTestCase(_WeatherTestBase):
    def test_uses_the_farmers_saved_location(self):
        self._seed_location(LOC_HOME, "Home District")
        self.fake.seed(
            "profiles",
            [
                {"id": "farmer-a", "full_name": "Farmer A", "role": "FARMER", "preferred_language": "en",
                 "location_id": LOC_HOME, "phone_number": None}
            ],
        )
        self._seed_observation(LOC_HOME, weather_service.now_utc(), temperature=32.0)

        profile = profile_service.get_profile("farmer-a")
        weather_ctx = _dashboard_weather_for(profile)

        self.assertEqual(weather_ctx.location_id, LOC_HOME)
        self.assertEqual(weather_ctx.weather.temperature_c, 32.0)

    def test_two_farmers_each_get_weather_for_their_own_saved_location(self):
        # Confirms this is genuinely self-service and keyed off each
        # caller's OWN profile, not a shared/global location.
        self._seed_location(LOC_HOME, "Home District")
        self._seed_location(LOC_FAR, "Far District")
        self.fake.seed(
            "profiles",
            [
                {"id": "farmer-a", "full_name": "Farmer A", "role": "FARMER", "preferred_language": "en",
                 "location_id": LOC_HOME, "phone_number": None},
                {"id": "farmer-b", "full_name": "Farmer B", "role": "FARMER", "preferred_language": "en",
                 "location_id": LOC_FAR, "phone_number": None},
            ],
        )
        self._seed_observation(LOC_HOME, weather_service.now_utc(), temperature=28.0)
        self._seed_observation(LOC_FAR, weather_service.now_utc(), temperature=19.0)

        weather_a = _dashboard_weather_for(profile_service.get_profile("farmer-a"))
        weather_b = _dashboard_weather_for(profile_service.get_profile("farmer-b"))

        self.assertEqual(weather_a.weather.temperature_c, 28.0)
        self.assertEqual(weather_b.weather.temperature_c, 19.0)

    def test_farmer_with_no_saved_location_never_reaches_weather_service(self):
        self.fake.seed(
            "profiles",
            [
                {"id": "farmer-c", "full_name": "Farmer C", "role": "FARMER", "preferred_language": "en",
                 "location_id": None, "phone_number": None}
            ],
        )
        profile = profile_service.get_profile("farmer-c")

        with unittest.mock.patch.object(weather_service, "get_weather_context") as mocked:
            weather_ctx = _dashboard_weather_for(profile)
            mocked.assert_not_called()

        self.assertIsNone(weather_ctx.weather)
        self.assertEqual(weather_ctx.unavailable_reason, _NO_SAVED_LOCATION_MESSAGE)


# ---------------------------------------------------------------------------
# 4. Incident-location independence (Section 5 of the phase brief)
# ---------------------------------------------------------------------------


class IncidentLocationIndependenceTestCase(_WeatherTestBase):
    def setUp(self):
        super().setUp()
        self._seed_location(LOC_HOME, "Home District")
        self._seed_location(LOC_FAR, "Far District")
        self.fake.seed(
            "profiles",
            [
                {"id": "farmer-a", "full_name": "Farmer A", "role": "FARMER", "preferred_language": "en",
                 "location_id": LOC_HOME, "phone_number": None},
                {"id": "farmer-b", "full_name": "Farmer B", "role": "FARMER", "preferred_language": "en",
                 "location_id": LOC_HOME, "phone_number": None},
            ],
        )
        self.fake.seed("symptoms", [{"id": "s1", "code": "FEVER", "category": "GENERAL", "severity_weight": 3}])

    def _submit(self, farmer_id, district):
        # FINAL BUG-FIX pass, req #3/#6: the incident location is now
        # free-text `address`, entered fresh for THIS report -- a brand-new
        # `locations` row is created every time (see
        # health_report_service.submit_health_report), never one shared with
        # the farmer's profile or any other report. Tests key off the
        # resulting district text rather than a preseeded location id.
        payload = HealthReportCreate(
            animal_type="CATTLE",
            affected_count=1,
            death_count=0,
            address={"village": f"Incident village ({district})", "district": district, "state": "Test State"},
            symptom_ids=["s1"],
        )
        return health_report_service.submit_health_report(farmer_id, payload)

    def test_reporting_from_a_different_location_does_not_overwrite_saved_profile(self):
        before = profile_service.get_profile("farmer-a")
        self.assertEqual(before.location_id, LOC_HOME)

        self._submit("farmer-a", "Far District")  # farmer is temporarily elsewhere with the herd

        after = profile_service.get_profile("farmer-a")
        self.assertEqual(after.location_id, LOC_HOME, "submitting an incident report must never touch profiles.location_id")

    def test_stored_report_location_is_the_incident_location_not_the_profile_location(self):
        response = self._submit("farmer-a", "Far District")
        stored = health_report_service.get_report_row(response.id)
        self.assertNotEqual(stored["location_id"], LOC_HOME)
        stored_location = geo_service.get_location(stored["location_id"])
        self.assertEqual(stored_location.district, "Far District")

    def test_official_jurisdiction_filtering_follows_report_location_not_farmer_profile_location(self):
        # farmer-a's saved location is Home District, but this incident is
        # reported from Far District (e.g. migrating with cattle).
        self._submit("farmer-a", "Far District")
        # farmer-b's incident genuinely happens at their own Home District --
        # this must NOT show up for an official scoped to Far District only.
        self._submit("farmer-b", "Home District")

        geo_service.set_official_districts("official-far", ["Far District"])
        summary = official_service.get_dashboard_summary("official-far")

        # Exactly one report is visible: the one whose *incident* location
        # falls in the official's jurisdiction, regardless of either
        # farmer's saved profile location (both are Home District).
        self.assertEqual(summary.total_reports, 1)

    def test_official_jurisdiction_scoped_to_home_district_sees_the_other_report(self):
        self._submit("farmer-a", "Far District")
        self._submit("farmer-b", "Home District")

        geo_service.set_official_districts("official-home", ["Home District"])
        summary = official_service.get_dashboard_summary("official-home")

        self.assertEqual(summary.total_reports, 1)


if __name__ == "__main__":
    unittest.main()


class WeatherHealthRiskTests(unittest.TestCase):
    """Weather-linked livestock health risks shown on the Farmer dashboard.

    These are CONTEXTUAL notes, not diagnoses, and they are wholly separate
    from the triage and surveillance engines — weather must never move an
    animal's or a village's risk level. The tests below pin both the
    thresholds and the hedged, non-diagnostic wording.
    """

    @staticmethod
    def _snapshot(temperature=None, humidity=None, rainfall=None):
        return WeatherSnapshot(
            location_id="loc-1",
            observed_at=datetime.now(timezone.utc),
            temperature_c=temperature,
            humidity_percent=humidity,
            rainfall_mm=rainfall,
            weather_condition=None,
            source="EXACT",
        )

    def _codes(self, **kwargs):
        return {risk.code for risk in weather_service._health_risks_for(self._snapshot(**kwargs))}

    def test_unremarkable_weather_produces_no_risks(self):
        # An ordinary day must say nothing rather than manufacture a warning:
        # a farmer who sees an alert every day stops reading them.
        self.assertEqual(self._codes(temperature=24, humidity=50, rainfall=0.0), set())

    def test_missing_readings_produce_no_risks(self):
        self.assertEqual(self._codes(), set())

    def test_heat_triggers_only_the_heat_risk(self):
        self.assertEqual(self._codes(temperature=38), {"HEAT_STRESS"})

    def test_cold_triggers_the_respiratory_risk(self):
        self.assertEqual(self._codes(temperature=6), {"COLD_STRESS_RESPIRATORY"})

    def test_heavy_rain_triggers_foot_and_water_risks(self):
        self.assertEqual(
            self._codes(rainfall=9.0),
            {"WET_GROUND_FOOT_HEALTH", "STANDING_WATER_CONTAMINATION"},
        )

    def test_vector_risk_needs_warmth_and_humidity_together(self):
        # Either alone is unremarkable; the combination is what matters.
        self.assertNotIn("VECTOR_ACTIVITY", self._codes(temperature=30, humidity=40))
        self.assertNotIn("VECTOR_ACTIVITY", self._codes(temperature=20, humidity=85))
        self.assertIn("VECTOR_ACTIVITY", self._codes(temperature=30, humidity=82))

    def test_thresholds_are_boundaries_not_approximations(self):
        self.assertIn("HEAT_STRESS", self._codes(temperature=weather_service.HEAT_STRESS_TEMP_C))
        self.assertNotIn(
            "HEAT_STRESS", self._codes(temperature=weather_service.HEAT_STRESS_TEMP_C - 0.1)
        )
        self.assertIn("COLD_STRESS_RESPIRATORY", self._codes(temperature=weather_service.COLD_STRESS_TEMP_C))

    def test_every_risk_is_hedged_and_never_diagnostic(self):
        risks = weather_service._health_risks_for(
            self._snapshot(temperature=38, humidity=85, rainfall=9.0)
        )
        self.assertTrue(risks)
        hedges = ("may increase", "may raise", "monitor", "may be useful", "typically increases")
        forbidden = ("diagnos", "is infected", "has disease", "confirmed", "outbreak of")
        for risk in risks:
            lowered = risk.message.lower()
            self.assertTrue(
                any(hedge in lowered for hedge in hedges),
                f"{risk.code} should be phrased as possibility: {risk.message}",
            )
            for word in forbidden:
                self.assertNotIn(word, lowered, f"{risk.code} must not read as a diagnosis")
            # Every risk states the reading that raised it.
            self.assertTrue(risk.because.strip(), f"{risk.code} must explain why it fired")

    def test_risks_are_attached_to_the_weather_context(self):
        context = WeatherContext(
            location_id="loc-1",
            weather=self._snapshot(temperature=38),
            health_risks=weather_service._health_risks_for(self._snapshot(temperature=38)),
        )
        self.assertEqual([r.code for r in context.health_risks], ["HEAT_STRESS"])
