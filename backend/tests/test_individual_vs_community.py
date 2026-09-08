"""
The separation between INDIVIDUAL triage and COMMUNITY surveillance.

This file is the executable statement of the rule the two engines exist to
enforce:

    A farmer can have a genuine emergency in their own herd — and that,
    on its own, is not evidence of anything happening in their village.

Every scenario in the rebuild brief's acceptance list is covered here, in
order, plus the boundary cases around the independent-reporter gate. If a
future change lets one household's reports drive a community risk level,
these tests fail.

Individual triage is exercised as a pure function (no database). Community
assessment is exercised through `surveillance_engine.assess_location`, which
takes already-loaded reports — so the scoring is tested directly rather than
through the persistence layer.
"""
import os
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core import cache  # noqa: E402
from app.services import geo_service, official_service, surveillance_engine  # noqa: E402
from app.services.triage_engine import (  # noqa: E402
    HIGH,
    LOW,
    MEDIUM,
    URGENT,
    SymptomInput,
    TriageInput,
    evaluate_triage,
)
from tests.fake_supabase import FakeSupabase  # noqa: E402

# Severity weights mirroring the real `symptoms` reference rows.
MILD = 3        # e.g. FEVER
MODERATE = 6    # e.g. DIARRHEA
SEVERE = 9      # e.g. DIFFICULTY_BREATHING

_LEVEL_ORDER = [LOW, MEDIUM, HIGH, URGENT]


def _report(
    report_id: str,
    reporter_id: str,
    *,
    days_ago: float = 1,
    symptoms=("FEVER",),
    affected_count: int = 3,
    death_count: int = 0,
    triage_level: str = "MEDIUM",
):
    """One row in the shape `assess_location` expects.

    `_created_dt` is what the engine actually windows on — it is normally
    derived in _fetch_reports_by_location; set directly here so these tests
    never touch the database.
    """
    created = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {
        "id": report_id,
        "reporter_id": reporter_id,
        "affected_count": affected_count,
        "death_count": death_count,
        "triage_level": triage_level,
        "symptom_codes": list(symptoms),
        "created_at": created.isoformat(),
        "_created_dt": created,
    }


def _assess(reports):
    return surveillance_engine.assess_location("loc-test", reports)


def _level(reports) -> str:
    evidence, score, _ = _assess(reports)
    if not evidence.has_independent_corroboration:
        return "NONE"
    return surveillance_engine._score_to_level(score)


class ScenarioOneOrdinarySingleReport(unittest.TestCase):
    """Brief scenario 1 — one farmer, one animal, moderate diarrhea.

    Expected: individual risk reasonable (not automatically critical);
    community risk stays at nothing.
    """

    def test_individual_risk_is_moderate_not_critical(self):
        outcome = evaluate_triage(
            TriageInput(
                affected_count=1,
                death_count=0,
                symptoms=[SymptomInput(code="DIARRHEA", severity_weight=MODERATE)],
                herd_size=1,
            )
        )
        self.assertEqual(outcome.triage_level, MEDIUM)
        self.assertNotIn(outcome.triage_level, (HIGH, URGENT))

    def test_no_community_signal_at_all(self):
        reports = [_report("r1", "farmer-1", affected_count=1, symptoms=("DIARRHEA",))]
        self.assertEqual(_level(reports), "NONE")


class ScenarioTwoOneFarmerManySickAnimals(unittest.TestCase):
    """Brief scenario 2 — one farmer with 5 animals, 3 severely affected.

    Expected: individual risk CAN be high; community risk must NOT
    automatically become high. This is the headline case for the whole
    separation, and the behaviour the previous engine got wrong.
    """

    def test_individual_risk_reaches_high(self):
        outcome = evaluate_triage(
            TriageInput(
                affected_count=3,
                death_count=0,
                symptoms=[SymptomInput(code="DIFFICULTY_BREATHING", severity_weight=SEVERE)],
                herd_size=5,
            )
        )
        self.assertIn(outcome.triage_level, (HIGH, URGENT))

    def test_individual_reasons_cite_the_herd_proportion(self):
        outcome = evaluate_triage(
            TriageInput(
                affected_count=3,
                death_count=0,
                symptoms=[SymptomInput(code="DIARRHEA", severity_weight=MODERATE)],
                herd_size=5,
            )
        )
        self.assertAlmostEqual(outcome.affected_proportion, 0.6)
        self.assertTrue(
            any("3 of 5" in reason for reason in outcome.reasons),
            f"expected a proportion reason, got {outcome.reasons}",
        )

    def test_community_risk_does_not_rise_at_all(self):
        # The same severe situation, filed as three separate reports by the
        # SAME farmer. Still one household; still no community evidence.
        reports = [
            _report("r1", "farmer-1", affected_count=3, triage_level="URGENT"),
            _report("r2", "farmer-1", affected_count=1, triage_level="URGENT"),
            _report("r3", "farmer-1", affected_count=1, triage_level="HIGH"),
        ]
        self.assertEqual(_level(reports), "NONE")

    def test_even_deaths_from_one_household_are_not_community_evidence(self):
        reports = [
            _report("r1", "farmer-1", affected_count=5, death_count=3, triage_level="URGENT")
        ]
        evidence, _, _ = _assess(reports)
        self.assertEqual(evidence.total_deaths, 3)
        self.assertEqual(evidence.reporters_with_deaths, 1)
        self.assertEqual(_level(reports), "NONE")


class ScenarioThreeIndependentFarmersOneVillage(unittest.TestCase):
    """Brief scenario 3 — several independent farmers in one village report
    similar symptoms in a short time. Expected: community risk increases."""

    def test_three_independent_households_produce_a_community_level(self):
        reports = [
            _report(f"r{i}", f"farmer-{i}", symptoms=("FEVER",), days_ago=i + 1) for i in range(3)
        ]
        self.assertIn(_level(reports), (surveillance_engine._score_to_level(35), "MEDIUM", "HIGH"))
        self.assertNotEqual(_level(reports), "NONE")

    def test_risk_rises_with_the_number_of_independent_sources(self):
        def score_for(household_count):
            reports = [
                _report(f"r{i}", f"farmer-{i}", symptoms=("FEVER",)) for i in range(household_count)
            ]
            return _assess(reports)[1]

        two, three, five = score_for(2), score_for(3), score_for(5)
        self.assertLess(two, three)
        self.assertLess(three, five)

    def test_many_independent_households_reach_high(self):
        reports = [
            _report(f"r{i}", f"farmer-{i}", symptoms=("FEVER",), affected_count=6, days_ago=(i % 4) + 1)
            for i in range(5)
        ]
        self.assertEqual(_level(reports), "HIGH")

    def test_the_same_report_volume_from_one_household_stays_at_nothing(self):
        """The control for the test above — identical reports, one reporter."""
        reports = [
            _report(f"r{i}", "farmer-1", symptoms=("FEVER",), affected_count=6, days_ago=(i % 4) + 1)
            for i in range(5)
        ]
        self.assertEqual(_level(reports), "NONE")


class ScenarioFourDistrictSpread(unittest.TestCase):
    """Brief scenario 4 — multiple villages in one district show similar
    escalating reports. Expected: DISTRICT risk increases.

    Exercised through the geospatial rollup, which is where district risk is
    actually computed. The rule under test is that a district is not simply
    the sum of its villages: spread across separate villages is its own
    signal, and one very bad village does not by itself make a district look
    district-wide.
    """

    def setUp(self):
        self.fake = FakeSupabase()
        self.patchers = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in (official_service, geo_service)
        ]
        for patcher in self.patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(cache.clear_all)

        self.fake.seed(
            "locations",
            [
                {"id": "v1", "village": "One", "block": None, "district": "Dt", "state": "S"},
                {"id": "v2", "village": "Two", "block": None, "district": "Dt", "state": "S"},
                {"id": "v3", "village": "Three", "block": None, "district": "Dt", "state": "S"},
            ],
        )

    def _seed(self, location_id, reporters, with_alert):
        now = datetime.now(timezone.utc).isoformat()
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": f"{location_id}-r{i}",
                    "reporter_id": f"{location_id}-farmer-{i}",
                    "location_id": location_id,
                    "animal_type": "CATTLE",
                    "affected_count": 3,
                    "death_count": 0,
                    "status": "NEW",
                    "triage_level": "MEDIUM",
                    "created_at": now,
                }
                for i in range(reporters)
            ],
        )
        if with_alert:
            self.fake.seed(
                "alerts",
                [
                    {
                        "id": f"{location_id}-alert",
                        "location_id": location_id,
                        "alert_type": "SYMPTOM_CLUSTER",
                        "risk_level": "MEDIUM",
                        "risk_score": 45.0,
                        "status": "ACTIVE",
                        "description": "d",
                        "report_count": reporters,
                        "signals": [],
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )

    def _district(self):
        data = official_service.get_geospatial_risk("official-unscoped")
        return next(d for d in data.districts if d.district == "Dt")

    def test_spread_across_villages_raises_district_risk(self):
        # Three villages, each with an independently-corroborated alert.
        for village in ("v1", "v2", "v3"):
            self._seed(village, reporters=2, with_alert=True)
        district = self._district()
        self.assertEqual(district.affected_village_count, 3)
        spread_score = district.risk_score

        # Same total activity concentrated in ONE village instead.
        self.fake.tables["health_reports"] = []
        self.fake.tables["alerts"] = []
        cache.clear_all()
        self._seed("v1", reporters=6, with_alert=True)
        concentrated = self._district()

        self.assertEqual(concentrated.affected_village_count, 1)
        self.assertGreater(
            spread_score,
            concentrated.risk_score,
            "activity spread across villages must read as a bigger district-level "
            "concern than the same volume in one village",
        )

    def test_map_severity_comes_from_the_engines_own_alert_level(self):
        # An area is coloured by the community alert level the surveillance
        # engine actually assigned, never by a severity the map re-derives.
        self._seed("v1", reporters=2, with_alert=True)
        for row in self.fake.tables["alerts"]:
            row["risk_level"] = "HIGH"
        data = official_service.get_geospatial_risk("official-unscoped")
        village = next(v for d in data.districts for b in d.blocks for v in b.villages)
        self.assertEqual(village.max_alert_level, "HIGH")
        # ...and it propagates upward for display, so a state is shown as at
        # least as serious as its worst district.
        self.assertEqual(data.districts[0].max_alert_level, "HIGH")
        self.assertEqual(data.states[0].max_alert_level, "HIGH")

    def test_an_area_with_no_alert_has_no_map_severity(self):
        self._seed("v1", reporters=2, with_alert=False)
        data = official_service.get_geospatial_risk("official-unscoped")
        village = next(v for d in data.districts for b in d.blocks for v in b.villages)
        self.assertIsNone(village.max_alert_level)
        self.assertIsNone(data.states[0].max_alert_level)

    def test_states_roll_up_from_their_districts(self):
        for village in ("v1", "v2"):
            self._seed(village, reporters=2, with_alert=True)
        data = official_service.get_geospatial_risk("official-unscoped")

        self.assertEqual(len(data.states), 1)
        state = data.states[0]
        self.assertEqual(state.state, "S")
        self.assertEqual(state.rank, 1)
        self.assertEqual(state.district_count, 1)
        self.assertEqual(state.affected_district_count, 1)
        # Every district in the flat ranked list knows its state, so the map
        # and the table cannot disagree about where a district is.
        self.assertTrue(all(d.state == "S" for d in data.districts))

    def test_villages_without_coordinates_are_not_given_a_position(self):
        self._seed("v1", reporters=2, with_alert=False)
        data = official_service.get_geospatial_risk("official-unscoped")
        villages = [v for d in data.districts for b in d.blocks for v in b.villages]
        self.assertTrue(villages)
        for village in villages:
            self.assertIsNone(village.latitude)
            self.assertIsNone(village.longitude)
        self.assertFalse(data.has_coordinates)

    def test_real_coordinates_are_surfaced_when_present(self):
        self._seed("v1", reporters=2, with_alert=False)
        for row in self.fake.tables["locations"]:
            if row["id"] == "v1":
                row["latitude"], row["longitude"] = 17.35, 78.35
        data = official_service.get_geospatial_risk("official-unscoped")
        village = next(v for d in data.districts for b in d.blocks for v in b.villages)
        self.assertAlmostEqual(village.latitude, 17.35)
        self.assertAlmostEqual(village.longitude, 78.35)
        self.assertTrue(data.has_coordinates)

    def test_one_village_does_not_earn_a_spread_bonus(self):
        self._seed("v1", reporters=3, with_alert=True)
        district = self._district()
        villages_total = sum(
            v.risk_score for block in district.blocks for v in block.villages
        )
        self.assertEqual(district.risk_score, villages_total)

    def test_village_risk_counts_households_not_reports(self):
        # One household filing many reports must not out-score several
        # households filing one each.
        now = datetime.now(timezone.utc).isoformat()
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": f"noisy-{i}",
                    "reporter_id": "one-loud-farmer",
                    "location_id": "v1",
                    "animal_type": "CATTLE",
                    "affected_count": 3,
                    "death_count": 0,
                    "status": "NEW",
                    "triage_level": "MEDIUM",
                    "created_at": now,
                }
                for i in range(8)
            ],
        )
        self._seed("v2", reporters=3, with_alert=False)
        data = official_service.get_geospatial_risk("official-unscoped")
        villages = {
            v.village: v for d in data.districts for b in d.blocks for v in b.villages
        }
        self.assertEqual(villages["One"].report_count, 8)
        self.assertEqual(villages["One"].reporter_count, 1)
        self.assertEqual(villages["Two"].reporter_count, 3)
        self.assertGreater(villages["Two"].risk_score, villages["One"].risk_score)


class ScenarioFiveHistoricalBaseline(unittest.TestCase):
    """Brief scenario 5 — repeated historical reports but no unusual increase.
    Expected: the baseline damps false outbreak classification."""

    def test_steady_reporting_does_not_score_a_baseline_deviation(self):
        # Two households now, plus a long history of similar volume.
        recent = [_report(f"n{i}", f"farmer-{i}", days_ago=2) for i in range(2)]
        history = [
            _report(f"h{i}", f"farmer-{i % 3}", days_ago=8 + i) for i in range(12)
        ]
        evidence, _, signals = _assess(recent + history)
        self.assertGreater(evidence.baseline_weekly_rate, 0)
        self.assertLess(evidence.baseline_ratio, surveillance_engine.INCREASE_RATIO_THRESHOLD)
        self.assertTrue(
            any("in line with this area's normal level" in s for s in signals),
            f"expected a 'normal level' signal, got {signals}",
        )

    def test_no_history_is_flagged_as_low_confidence_not_as_a_spike(self):
        reports = [_report(f"r{i}", f"farmer-{i}") for i in range(2)]
        evidence, _, signals = _assess(reports)
        self.assertEqual(evidence.baseline_weekly_rate, 0.0)
        # Absence of history must not be scored as a deviation...
        self.assertEqual(evidence.baseline_ratio, 0.0)
        # ...and must be said out loud.
        self.assertTrue(
            any("little prior reporting history" in s for s in signals),
            f"expected a confidence caveat, got {signals}",
        )


class ScenarioSixSuddenIncreaseAboveBaseline(unittest.TestCase):
    """Brief scenario 6 — a sudden increase above baseline from independent
    farms. Expected: community risk increases."""

    def test_spike_above_baseline_is_detected_and_scored(self):
        recent = [_report(f"n{i}", f"farmer-{i}", days_ago=1) for i in range(6)]
        thin_history = [_report("h0", "farmer-0", days_ago=15)]
        evidence, score, signals = _assess(recent + thin_history)

        self.assertGreaterEqual(
            evidence.baseline_ratio, surveillance_engine.INCREASE_RATIO_THRESHOLD
        )
        self.assertTrue(
            any("own recent baseline" in s for s in signals),
            f"expected a baseline-deviation signal, got {signals}",
        )
        # The same six independent households with NO prior history score
        # lower: the deviation is real evidence and is worth points, but its
        # absence is not held against the location either.
        _, score_without_history, _ = _assess(recent)
        self.assertGreater(score, score_without_history)

    def test_a_one_household_spike_is_not_an_increase(self):
        recent = [_report(f"n{i}", "farmer-1", days_ago=1) for i in range(6)]
        thin_history = [_report("h0", "farmer-1", days_ago=15)]
        self.assertEqual(_level(recent + thin_history), "NONE")


class ScenarioSevenMortalityAcrossFarms(unittest.TestCase):
    """Brief scenario 7 — severe mortality across multiple independent
    reports. Expected: a high community response when evidence supports it."""

    def test_deaths_across_several_households_reach_high(self):
        reports = [
            _report(
                f"r{i}", f"farmer-{i}", affected_count=8, death_count=3,
                triage_level="URGENT", days_ago=i + 1,
            )
            for i in range(4)
        ]
        evidence, _, _ = _assess(reports)
        self.assertEqual(evidence.reporters_with_deaths, 4)
        self.assertEqual(_level(reports), "HIGH")

    def test_the_same_death_toll_on_one_farm_does_not(self):
        reports = [
            _report("r1", "farmer-1", affected_count=32, death_count=12, triage_level="URGENT")
        ]
        self.assertEqual(_level(reports), "NONE")

    def test_mortality_from_one_household_is_explicitly_explained_away(self):
        # Two households reporting, but only one of them has deaths: the
        # mortality component must score zero AND say why.
        reports = [
            _report("r1", "farmer-1", affected_count=6, death_count=4),
            _report("r2", "farmer-2", affected_count=2, death_count=0),
        ]
        _, _, signals = _assess(reports)
        self.assertTrue(
            any("all from one farm" in s for s in signals),
            f"expected the single-farm mortality caveat, got {signals}",
        )


class IndependentReporterGate(unittest.TestCase):
    """The boundary itself."""

    def test_one_household_never_corroborates(self):
        reports = [_report(f"r{i}", "farmer-1") for i in range(10)]
        evidence, score, signals = _assess(reports)
        self.assertFalse(evidence.has_independent_corroboration)
        self.assertEqual(score, 0.0)
        self.assertEqual(signals, [])

    def test_two_households_is_the_minimum_that_does(self):
        reports = [_report("r1", "farmer-1"), _report("r2", "farmer-2")]
        evidence, score, _ = _assess(reports)
        self.assertTrue(evidence.has_independent_corroboration)
        self.assertGreater(score, 0.0)

    def test_symptom_concordance_counts_households_not_reports(self):
        # One farmer reporting FEVER five times is one household's opinion.
        many_from_one = [_report(f"r{i}", "farmer-1", symptoms=("FEVER",)) for i in range(5)]
        many_from_one.append(_report("other", "farmer-2", symptoms=("COUGH",)))
        evidence, _, _ = _assess(many_from_one)
        self.assertEqual(evidence.reporters_sharing_top_symptom, 1)

    def test_reports_with_no_reporter_id_count_as_separate_sources(self):
        # Conservative direction: unattributable reports must not silently
        # merge into one pseudo-household.
        reports = [
            {**_report("r1", "farmer-1"), "reporter_id": None},
            {**_report("r2", "farmer-2"), "reporter_id": None},
        ]
        evidence, _, _ = _assess(reports)
        self.assertEqual(evidence.distinct_reporters, 2)


class IndividualEngineIndependence(unittest.TestCase):
    """Individual triage must never consult community state, and community
    state must never be derivable from a single triage result."""

    def test_triage_is_a_pure_function_of_its_own_input(self):
        payload = TriageInput(
            affected_count=2,
            death_count=0,
            symptoms=[SymptomInput(code="FEVER", severity_weight=MILD)],
            herd_size=10,
        )
        first = evaluate_triage(payload)
        second = evaluate_triage(payload)
        self.assertEqual(first.triage_level, second.triage_level)
        self.assertEqual(first.risk_score, second.risk_score)

    def test_proportion_rules_are_skipped_without_a_denominator(self):
        # A report linked to neither an animal nor a herd must score exactly
        # as it did before the proportion rules existed.
        without = evaluate_triage(
            TriageInput(
                affected_count=2,
                death_count=0,
                symptoms=[SymptomInput(code="FEVER", severity_weight=MILD)],
                herd_size=None,
            )
        )
        self.assertIsNone(without.affected_proportion)
        self.assertEqual(without.triage_level, LOW)

    def test_tiny_groups_do_not_trigger_the_proportion_rule(self):
        # 1 of 2 animals is "50%" but is really just one sick animal.
        outcome = evaluate_triage(
            TriageInput(
                affected_count=1,
                death_count=0,
                symptoms=[SymptomInput(code="FEVER", severity_weight=MILD)],
                herd_size=2,
            )
        )
        self.assertEqual(outcome.triage_level, LOW)

    def test_persistent_symptoms_raise_individual_risk_conservatively(self):
        base = dict(
            affected_count=1,
            death_count=0,
            symptoms=[SymptomInput(code="FEVER", severity_weight=MILD)],
        )
        fresh = evaluate_triage(TriageInput(**base, symptom_duration_days=1))
        lingering = evaluate_triage(TriageInput(**base, symptom_duration_days=10))
        self.assertEqual(fresh.triage_level, LOW)
        self.assertEqual(lingering.triage_level, MEDIUM)
        # Never manufactures HIGH on its own.
        self.assertNotIn(lingering.triage_level, (HIGH, URGENT))

    def test_improving_symptoms_are_not_escalated_for_duration(self):
        outcome = evaluate_triage(
            TriageInput(
                affected_count=1,
                death_count=0,
                symptoms=[SymptomInput(code="FEVER", severity_weight=MILD)],
                symptom_duration_days=30,
                condition_trend="IMPROVING",
            )
        )
        self.assertEqual(outcome.triage_level, LOW)


class ExplainabilityTests(unittest.TestCase):
    """Both engines must be able to say why, in plain language."""

    def test_every_community_score_comes_with_signals(self):
        reports = [
            _report(f"r{i}", f"farmer-{i}", affected_count=6, death_count=1, days_ago=i + 1)
            for i in range(3)
        ]
        _, score, signals = _assess(reports)
        self.assertGreater(score, 0)
        self.assertTrue(signals)
        self.assertTrue(all(isinstance(s, str) and s.strip() for s in signals))

    def test_community_signals_name_independent_farms_not_report_counts(self):
        reports = [_report(f"r{i}", f"farmer-{i}") for i in range(3)]
        _, _, signals = _assess(reports)
        self.assertTrue(
            any("independent farms" in s for s in signals),
            f"the leading signal should be about independent sources, got {signals}",
        )

    def test_individual_reasons_are_never_empty(self):
        outcome = evaluate_triage(
            TriageInput(affected_count=1, death_count=0, symptoms=[])
        )
        self.assertTrue(outcome.reasons)


if __name__ == "__main__":
    unittest.main()
