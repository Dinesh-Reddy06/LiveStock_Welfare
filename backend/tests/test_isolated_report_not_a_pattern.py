"""
One report is not a pattern.

THE BUG THIS PINS
-----------------
A farmer created a single animal in Narsingi and filed one basic report: one
sheep, one symptom (EXCESSIVE_SALIVATION, severity 7), no deaths, condition
trend unknown, no start date. The result came back HIGH, which drives the
prominent "Veterinary attention is recommended" banner and whose farmer-facing
explanation reads "involves multiple animals, a serious symptom, or another
pattern this system treats seriously".

None of that was true of the report. The cause was Rule 4 of the individual
triage engine, which mapped ONE SYMPTOM'S concern weight straight onto a
whole-report urgency: `max_severity >= 7 -> HIGH`, with nothing else required.
`severity_weight` says how worrying a sign is to SEE; it says nothing about
how serious the case is.

That rule had already been wrong once in exactly this shape — it read
`>= 5 -> HIGH` and was raised to 7, which fixed the eight symptoms at 5-6 and
left the same defect one rung up. So these tests pin the PROPERTY rather than
the numbers: a lone symptom in a lone animal never reaches a level that claims
multiple animals or a pattern, whatever the severity scale is retuned to.

The three cases the fix has to satisfy, and each is tested at both levels of
the system — individual triage AND community surveillance:

  1. A single isolated report does not trigger pattern-based vet action.
  2. Genuinely corroborated evidence still escalates, exactly as before.
  3. Unrelated reports do not combine into a pattern.
"""
import os
import sys
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from app.services import surveillance_engine  # noqa: E402
from app.services.triage_engine import (  # noqa: E402
    HIGH,
    LOW,
    MEDIUM,
    URGENT,
    SymptomInput,
    TriageInput,
    evaluate_triage,
)

# Real severity weights from the deployed `symptoms` reference table.
LETHARGY = 3
FEVER = 4
DIARRHEA = 6
BLOATING = 7             # SERIOUS: worth attention, not an emergency alone
EXCESSIVE_SALIVATION = 7  # the symptom in the actual report
ABNORMAL_BEHAVIOR = 8    # CRITICAL: an emergency in a single animal
PARALYSIS = 10

# Levels that make the farmer-facing result claim a serious case and show the
# prominent vet banner. This is the set the reported bug wrongly landed in —
# see PROMINENT_LEVELS in frontend/src/pages/ReportResult.tsx, which this
# mirrors deliberately.
PROMINENT_LEVELS = {HIGH, URGENT}


def _triage(**overrides):
    """The reported reproduction case by default: one animal, one serious
    symptom, nothing else known."""
    kwargs = {
        "affected_count": 1,
        "death_count": 0,
        "symptoms": [SymptomInput(code="EXCESSIVE_SALIVATION", severity_weight=EXCESSIVE_SALIVATION)],
        "condition_trend": "UNKNOWN",
        "herd_size": 1,
        "symptom_duration_days": None,
    }
    kwargs.update(overrides)
    return evaluate_triage(TriageInput(**kwargs))


def _report(report_id, reporter_id, *, days_ago=1, symptoms=("FEVER",), affected_count=1,
            death_count=0, triage_level="MEDIUM"):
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


_label_patch = None


def setUpModule():
    """The detectors phrase their descriptions with a human location name,
    which is a database read. These tests are about the DECISIONS, not the
    wording, so the label is stubbed and nothing here touches Supabase."""
    global _label_patch
    _label_patch = unittest.mock.patch.object(
        surveillance_engine, "_location_label", return_value="Narsingi, Ranga Reddy"
    )
    _label_patch.start()


def tearDownModule():
    if _label_patch is not None:
        _label_patch.stop()


def _community_level(reports):
    evidence, score, _ = surveillance_engine.assess_location("loc-narsingi", reports)
    if not evidence.has_independent_corroboration:
        return "NONE"
    return surveillance_engine._score_to_level(score)


def _patterns(reports):
    """Which named patterns the detectors claim to see, if any."""
    evidence = surveillance_engine._build_evidence("loc-narsingi", reports)
    found = []
    for detector in surveillance_engine._DETECTORS:
        result = detector(evidence)
        if result:
            found.append(result[0])
    return found


# ---------------------------------------------------------------------------
# 1. A single isolated report is not a pattern, and does not demand a vet
# ---------------------------------------------------------------------------


class SingleIsolatedReportTests(unittest.TestCase):
    def test_the_reported_case_is_not_flagged_as_a_serious_case(self):
        # THE REGRESSION. One sheep, one serious symptom, nothing else.
        outcome = _triage()
        self.assertEqual(outcome.triage_level, MEDIUM)
        self.assertNotIn(
            outcome.triage_level,
            PROMINENT_LEVELS,
            "a lone symptom in a lone animal must not produce the prominent "
            "'veterinary attention is recommended' result",
        )

    def test_it_is_not_dismissed_either(self):
        # The opposite failure would be just as wrong: a serious sign is still
        # a serious sign, and must not fall to LOW ("no urgent action needed").
        self.assertNotEqual(_triage().triage_level, LOW)

    def test_the_reason_says_why_it_stopped_at_monitoring(self):
        reasons = " ".join(_triage().reasons).lower()
        self.assertIn("high severity", reasons)
        self.assertIn("only indication", reasons)

    def test_no_lone_symptom_reaches_a_serious_case_at_any_severity_below_critical(self):
        # Pins the PROPERTY, not the cutoff — this is the assertion that would
        # have caught the same bug the first time the threshold was retuned.
        for weight in range(1, 8):
            with self.subTest(severity_weight=weight):
                outcome = _triage(
                    symptoms=[SymptomInput(code="X", severity_weight=weight)]
                )
                self.assertNotIn(outcome.triage_level, PROMINENT_LEVELS)

    def test_a_single_report_produces_no_community_pattern(self):
        reports = [_report("r1", "farmer-1", symptoms=("EXCESSIVE_SALIVATION",))]
        self.assertEqual(_community_level(reports), "NONE")
        self.assertEqual(_patterns(reports), [])

    def test_a_new_report_cannot_satisfy_its_own_pattern_conditions(self):
        # The submitted report IS inside the surveillance window when detection
        # runs, so the only thing standing between it and a self-made outbreak
        # is the independent-household gate. Pinning that directly.
        just_filed = [_report("r-new", "farmer-1", days_ago=0, affected_count=1)]
        self.assertEqual(_patterns(just_filed), [])
        self.assertEqual(_community_level(just_filed), "NONE")

    def test_one_household_filing_repeatedly_is_still_not_a_pattern(self):
        same_farm = [
            _report(f"r{i}", "farmer-1", days_ago=i, symptoms=("EXCESSIVE_SALIVATION",))
            for i in range(1, 6)
        ]
        self.assertEqual(_patterns(same_farm), [])
        self.assertEqual(_community_level(same_farm), "NONE")

    def test_a_single_animal_gets_no_proportion_bonus_in_the_score(self):
        # 1 of 1 is trivially "100% of the group" and told us nothing, yet it
        # collected the full proportion bonus — so one sick animal scored
        # HIGHER than one sick animal out of five hundred, which is backwards.
        alone = _triage(symptoms=[SymptomInput(code="DIARRHEA", severity_weight=DIARRHEA)], herd_size=1)
        in_a_big_herd = _triage(
            symptoms=[SymptomInput(code="DIARRHEA", severity_weight=DIARRHEA)], herd_size=500
        )
        self.assertEqual(alone.risk_score, in_a_big_herd.risk_score)
        self.assertGreaterEqual(alone.risk_score, in_a_big_herd.risk_score)

    def test_a_meaningful_proportion_still_raises_the_score(self):
        few = _triage(affected_count=1, herd_size=20)
        many = _triage(affected_count=15, herd_size=20)
        self.assertGreater(many.risk_score, few.risk_score)


# ---------------------------------------------------------------------------
# 2. Genuine evidence still escalates — nothing was weakened globally
# ---------------------------------------------------------------------------


class GenuineEscalationIsPreservedTests(unittest.TestCase):
    def test_a_critical_symptom_alone_is_still_urgent(self):
        # Paralysis or difficulty breathing in one animal IS an emergency, and
        # the fix must not have touched that.
        self.assertEqual(
            _triage(symptoms=[SymptomInput(code="PARALYSIS", severity_weight=PARALYSIS)]).triage_level,
            URGENT,
        )
        self.assertEqual(
            _triage(
                symptoms=[SymptomInput(code="ABNORMAL_BEHAVIOR", severity_weight=ABNORMAL_BEHAVIOR)]
            ).triage_level,
            URGENT,
        )

    def test_a_serious_symptom_with_a_second_symptom_reaches_high(self):
        # The other real HIGH report in this deployment: BLOATING + DIARRHEA in
        # one animal. It must stay HIGH.
        outcome = _triage(
            symptoms=[
                SymptomInput(code="BLOATING", severity_weight=BLOATING),
                SymptomInput(code="DIARRHEA", severity_weight=DIARRHEA),
            ]
        )
        self.assertEqual(outcome.triage_level, HIGH)

    def test_a_serious_symptom_spread_to_more_animals_reaches_high(self):
        self.assertEqual(_triage(affected_count=2, herd_size=10).triage_level, HIGH)

    def test_a_serious_symptom_that_is_worsening_still_escalates(self):
        self.assertIn(_triage(condition_trend="WORSENING").triage_level, PROMINENT_LEVELS)

    def test_a_serious_symptom_with_a_death_still_escalates(self):
        self.assertIn(_triage(death_count=1).triage_level, PROMINENT_LEVELS)

    def test_a_serious_symptom_persisting_for_a_week_reaches_high(self):
        self.assertEqual(_triage(symptom_duration_days=9).triage_level, HIGH)

    def test_a_serious_symptom_across_much_of_a_herd_reaches_high(self):
        self.assertEqual(_triage(affected_count=6, herd_size=10).triage_level, HIGH)

    def test_deaths_and_scale_are_untouched_by_this_fix(self):
        outcome = _triage(
            affected_count=10,
            death_count=3,
            symptoms=[SymptomInput(code="LETHARGY", severity_weight=LETHARGY)],
            herd_size=12,
        )
        self.assertEqual(outcome.triage_level, URGENT)

    def test_matching_reports_from_independent_farms_do_form_a_pattern(self):
        # The case that SHOULD fire: separate households, same symptom, same
        # place, same window.
        reports = [
            _report("r1", "farmer-1", symptoms=("EXCESSIVE_SALIVATION",)),
            _report("r2", "farmer-2", symptoms=("EXCESSIVE_SALIVATION",)),
            _report("r3", "farmer-3", symptoms=("EXCESSIVE_SALIVATION",)),
        ]
        self.assertIn("SYMPTOM_CLUSTER", _patterns(reports))
        self.assertNotEqual(_community_level(reports), "NONE")

    def test_deaths_across_independent_farms_do_form_a_pattern(self):
        reports = [
            _report("r1", "farmer-1", affected_count=5, death_count=2, triage_level="URGENT"),
            _report("r2", "farmer-2", affected_count=4, death_count=2, triage_level="URGENT"),
        ]
        self.assertIn("HIGH_MORTALITY", _patterns(reports))


# ---------------------------------------------------------------------------
# 3. Unrelated reports do not combine into a pattern
# ---------------------------------------------------------------------------


class UnrelatedReportsDoNotFormAPatternTests(unittest.TestCase):
    def test_two_farms_reporting_different_symptoms_are_not_a_symptom_cluster(self):
        # Two households, one place, one window — but nothing in common. A
        # cluster claim needs an AGREED sign, not merely two reports.
        reports = [
            _report("r1", "farmer-1", symptoms=("EXCESSIVE_SALIVATION",)),
            _report("r2", "farmer-2", symptoms=("LAMENESS",)),
        ]
        self.assertNotIn("SYMPTOM_CLUSTER", _patterns(reports))

    def test_agreement_is_on_the_symptom_code_not_the_report_count(self):
        # Farmer 1 files three different symptoms; farmer 2 files a fourth.
        # Four reports, two households, zero agreement.
        reports = [
            _report("r1", "farmer-1", symptoms=("FEVER",)),
            _report("r2", "farmer-1", symptoms=("DIARRHEA",)),
            _report("r3", "farmer-1", symptoms=("LETHARGY",)),
            _report("r4", "farmer-2", symptoms=("BLOATING",)),
        ]
        self.assertNotIn("SYMPTOM_CLUSTER", _patterns(reports))

    def test_reports_outside_the_window_do_not_corroborate_a_recent_one(self):
        # One report now, one from long before the cluster window. Two
        # households on paper, but not at the same time.
        cutoff = surveillance_engine.CLUSTER_WINDOW_DAYS
        reports = [
            _report("r-now", "farmer-1", days_ago=0, symptoms=("EXCESSIVE_SALIVATION",)),
            _report("r-old", "farmer-2", days_ago=cutoff + 5, symptoms=("EXCESSIVE_SALIVATION",)),
        ]
        self.assertNotIn("SYMPTOM_CLUSTER", _patterns(reports))
        self.assertEqual(_community_level(reports), "NONE")

    def test_a_different_place_is_a_different_assessment(self):
        # Locations are assessed one at a time and never pooled, so a report
        # elsewhere cannot corroborate this one. Narsingi and Gandamguda are
        # both in Ranga Reddy — proximity is not corroboration.
        narsingi = [_report("r1", "farmer-1", symptoms=("EXCESSIVE_SALIVATION",))]
        gandamguda = [_report("r2", "farmer-2", symptoms=("EXCESSIVE_SALIVATION",))]
        self.assertEqual(_patterns(narsingi), [])
        self.assertEqual(_patterns(gandamguda), [])

    def test_a_single_severe_individual_case_does_not_become_community_evidence(self):
        # The hard separation between the two engines: one household's genuine
        # emergency is an emergency, and is still not an outbreak.
        outcome = _triage(
            affected_count=8, death_count=4,
            symptoms=[SymptomInput(code="PARALYSIS", severity_weight=PARALYSIS)],
            herd_size=10,
        )
        self.assertEqual(outcome.triage_level, URGENT)

        one_farm = [
            _report("r1", "farmer-1", affected_count=8, death_count=4, triage_level="URGENT")
        ]
        self.assertEqual(_community_level(one_farm), "NONE")
        self.assertEqual(_patterns(one_farm), [])


if __name__ == "__main__":
    unittest.main()
