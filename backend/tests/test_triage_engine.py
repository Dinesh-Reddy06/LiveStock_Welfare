"""
Unit tests for the pure-Python Triage Engine (no DB, no network, no FastAPI
required — run with: python -m unittest discover -s backend/tests -v
or, once dependencies are installed: pytest backend/tests).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.triage_engine import (  # noqa: E402
    HIGH,
    LOW,
    MEDIUM,
    URGENT,
    SymptomInput,
    TriageInput,
    evaluate_triage,
    guidance_for,
)


def make_input(**overrides):
    defaults = dict(affected_count=1, death_count=0, symptoms=[], condition_trend=None)
    defaults.update(overrides)
    return TriageInput(**defaults)


class TriageEngineTests(unittest.TestCase):
    def test_single_animal_mild_symptom_is_low(self):
        outcome = evaluate_triage(
            make_input(symptoms=[SymptomInput(code="MILD_COUGH", severity_weight=1)])
        )
        self.assertEqual(outcome.triage_level, LOW)
        self.assertTrue(outcome.reasons)

    def test_no_symptoms_no_deaths_is_low(self):
        outcome = evaluate_triage(make_input())
        self.assertEqual(outcome.triage_level, LOW)
        self.assertIn("No high-risk indicators", outcome.reasons[0])

    def test_any_death_is_at_least_medium(self):
        outcome = evaluate_triage(make_input(affected_count=5, death_count=1))
        self.assertIn(outcome.triage_level, (MEDIUM, HIGH, URGENT))
        self.assertTrue(any("death" in r.lower() for r in outcome.reasons))

    def test_high_mortality_rate_is_urgent(self):
        outcome = evaluate_triage(make_input(affected_count=10, death_count=4))  # 40%
        self.assertEqual(outcome.triage_level, URGENT)

    def test_large_affected_group_reaches_high(self):
        outcome = evaluate_triage(make_input(affected_count=12, death_count=0))
        self.assertEqual(outcome.triage_level, HIGH)

    def test_moderate_group_size_is_medium(self):
        outcome = evaluate_triage(make_input(affected_count=4, death_count=0))
        self.assertEqual(outcome.triage_level, MEDIUM)

    def test_very_high_severity_symptom_is_urgent(self):
        outcome = evaluate_triage(
            make_input(symptoms=[SymptomInput(code="SEVERE_NEURO", severity_weight=9)])
        )
        self.assertEqual(outcome.triage_level, URGENT)

    def test_multiple_moderate_symptoms_compound_to_high(self):
        outcome = evaluate_triage(
            make_input(
                symptoms=[
                    SymptomInput(code="FEVER", severity_weight=4),
                    SymptomInput(code="WEAKNESS", severity_weight=4),
                    SymptomInput(code="COUGH", severity_weight=4),
                ]
            )
        )
        self.assertEqual(outcome.triage_level, HIGH)

    def test_worsening_trend_escalates_by_one_step(self):
        stable = evaluate_triage(
            make_input(affected_count=4, condition_trend="STABLE")
        )
        worsening = evaluate_triage(
            make_input(affected_count=4, condition_trend="WORSENING")
        )
        levels = [LOW, MEDIUM, HIGH, URGENT]
        self.assertGreater(levels.index(worsening.triage_level), levels.index(stable.triage_level))

    def test_worsening_trend_never_downgrades_and_caps_at_urgent(self):
        outcome = evaluate_triage(
            make_input(
                affected_count=15,
                death_count=6,
                symptoms=[SymptomInput(code="X", severity_weight=9)],
                condition_trend="WORSENING",
            )
        )
        self.assertEqual(outcome.triage_level, URGENT)

    def test_progression_matches_readme_demo_flow(self):
        """README §17: Normal Activity -> Increasing Reports -> Suspicious
        Cluster -> Alert is a community-level progression, but the same
        escalating-severity idea should hold for a single report's inputs."""
        normal = evaluate_triage(make_input(affected_count=1, death_count=0))
        increasing = evaluate_triage(make_input(affected_count=5, death_count=0))
        severe = evaluate_triage(make_input(affected_count=12, death_count=5))
        levels = [LOW, MEDIUM, HIGH, URGENT]
        self.assertLessEqual(levels.index(normal.triage_level), levels.index(increasing.triage_level))
        self.assertLess(levels.index(increasing.triage_level), levels.index(severe.triage_level))

    def test_invalid_inputs_raise(self):
        with self.assertRaises(ValueError):
            evaluate_triage(make_input(affected_count=0))
        with self.assertRaises(ValueError):
            evaluate_triage(make_input(affected_count=2, death_count=3))
        with self.assertRaises(ValueError):
            evaluate_triage(make_input(affected_count=2, death_count=-1))

    def test_guidance_never_mentions_a_diagnosis(self):
        for level in (LOW, MEDIUM, HIGH, URGENT):
            text = guidance_for(level).lower()
            for banned in ("disease", "infection", "virus", "diagnos"):
                self.assertNotIn(banned, text)

    def test_all_levels_are_valid_db_values(self):
        valid = {LOW, MEDIUM, HIGH, URGENT}
        for affected, deaths, trend in [
            (1, 0, None),
            (4, 0, None),
            (12, 0, None),
            (10, 4, None),
            (2, 0, "WORSENING"),
        ]:
            outcome = evaluate_triage(make_input(affected_count=affected, death_count=deaths, condition_trend=trend))
            self.assertIn(outcome.triage_level, valid)


if __name__ == "__main__":
    unittest.main()
