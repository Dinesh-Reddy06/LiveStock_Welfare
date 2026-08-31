"""
MAJOR PHASE 1 — Diagnostic/veterinary facilities (section E), sample
collection + lab/diagnostic referral (section F), and case escalation
(section G).

Same FakeSupabase service-layer approach as every other test file here (see
fake_supabase.py's own docstring) — real production service functions are
imported and exercised directly, not re-implemented.
"""
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.diagnostics import DiagnosticReferralCreate, DiagnosticReferralStatusUpdate  # noqa: E402
from app.models.escalation import CaseEscalationCreate, CaseEscalationStatusUpdate  # noqa: E402
from app.services import (  # noqa: E402
    diagnostic_service,
    escalation_service,
    facility_service,
    geo_service,
    health_report_service,
    media_service,
    profile_service,
)
from app.services.diagnostic_service import DiagnosticError  # noqa: E402
from app.services.escalation_service import EscalationError  # noqa: E402

_MODULES_USING_SUPABASE_ADMIN = [
    diagnostic_service,
    escalation_service,
    facility_service,
    geo_service,
    health_report_service,
    media_service,
    profile_service,
]

FARMER = "farmer-1"
VET_1 = "vet-1"
VET_2 = "vet-2"  # never assigned to any case below
OFFICIAL_1 = "official-1"
LOCATION_ID = "loc-1"
LOCATION_ID_2 = "loc-2"
LAB_ID = "lab-1"
HOSPITAL_ID = "hospital-1"


def _seed_base(fake: FakeSupabase) -> None:
    fake.seed(
        "profiles",
        [
            {"id": FARMER, "full_name": "Farmer One", "role": "FARMER", "preferred_language": "en",
             "location_id": LOCATION_ID, "phone_number": "9876500000"},
            {"id": VET_1, "full_name": "Dr. Vet One", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": VET_2, "full_name": "Dr. Vet Two", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": OFFICIAL_1, "full_name": "Official One", "role": "OFFICIAL", "preferred_language": "en",
             "location_id": None, "phone_number": None},
        ],
    )
    fake.seed(
        "locations",
        [
            {"id": LOCATION_ID, "village": "Testville", "block": "Testblock",
             "district": "Alpha District", "state": "Test State"},
            {"id": LOCATION_ID_2, "village": "Otherville", "block": "Otherblock",
             "district": "Beta District", "state": "Test State"},
        ],
    )
    fake.seed(
        "facilities",
        [
            {"id": LAB_ID, "name": "Alpha District Lab", "facility_type": "LABORATORY",
             "location_id": LOCATION_ID, "phone_number": "080-1111", "notes": None},
            {"id": HOSPITAL_ID, "name": "Beta Veterinary Hospital", "facility_type": "HOSPITAL",
             "location_id": LOCATION_ID_2, "phone_number": None, "notes": None},
        ],
    )


def _seed_report(fake, report_id, status="UNDER_REVIEW", assigned_vet_id=None, location_id=LOCATION_ID):
    fake.seed(
        "health_reports",
        [{"id": report_id, "reporter_id": FARMER, "animal_id": None, "herd_id": None,
          "location_id": location_id, "animal_type": "CATTLE", "affected_count": 2, "death_count": 0,
          "condition_trend": "WORSENING", "description": None, "triage_level": "HIGH", "risk_score": 7,
          "status": status, "assigned_vet_id": assigned_vet_id,
          "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}],
    )


class FacilityServiceTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        _seed_base(self.fake)

    def test_lists_all_facilities_unfiltered(self):
        facilities = facility_service.list_facilities()
        self.assertEqual({f.id for f in facilities}, {LAB_ID, HOSPITAL_ID})

    def test_district_filter_narrows_results(self):
        facilities = facility_service.list_facilities(district="Alpha District")
        self.assertEqual([f.id for f in facilities], [LAB_ID])

    def test_district_filter_with_no_matches_is_empty_not_an_error(self):
        self.assertEqual(facility_service.list_facilities(district="Nowhere District"), [])

    def test_get_unknown_facility_returns_none(self):
        self.assertIsNone(facility_service.get_facility("ghost"))


class DiagnosticReferralTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        _seed_base(self.fake)
        _seed_report(self.fake, "r1", assigned_vet_id=VET_1)

    def test_only_the_assigned_vet_may_request_a_referral(self):
        with self.assertRaises(DiagnosticError) as ctx:
            diagnostic_service.request_referral("r1", VET_2, DiagnosticReferralCreate(facility_id=LAB_ID))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_unknown_facility_is_rejected(self):
        with self.assertRaises(DiagnosticError) as ctx:
            diagnostic_service.request_referral("r1", VET_1, DiagnosticReferralCreate(facility_id="ghost"))
        self.assertEqual(ctx.exception.status_code, 422)

    def test_assigned_vet_can_request_a_referral(self):
        referral = diagnostic_service.request_referral(
            "r1", VET_1, DiagnosticReferralCreate(facility_id=LAB_ID, sample_type="Blood")
        )
        self.assertEqual(referral.status, "REQUESTED")
        self.assertEqual(referral.facility.id, LAB_ID)
        self.assertEqual(referral.requested_by, VET_1)
        self.assertIsNone(referral.sample_collected_at)

    def test_full_forward_lifecycle_sets_the_right_timestamp_each_step(self):
        referral = diagnostic_service.request_referral("r1", VET_1, DiagnosticReferralCreate(facility_id=LAB_ID))

        step1 = diagnostic_service.update_referral_status(
            "r1", referral.id, VET_1, DiagnosticReferralStatusUpdate(status="SAMPLE_COLLECTED")
        )
        self.assertEqual(step1.status, "SAMPLE_COLLECTED")
        self.assertIsNotNone(step1.sample_collected_at)
        self.assertIsNone(step1.sent_at)

        step2 = diagnostic_service.update_referral_status(
            "r1", referral.id, VET_1, DiagnosticReferralStatusUpdate(status="SENT")
        )
        self.assertEqual(step2.status, "SENT")
        self.assertIsNotNone(step2.sent_at)
        self.assertIsNone(step2.result_at)

        # result_notes only recorded when actually transitioning to
        # RESULT_AVAILABLE with notes supplied.
        step3 = diagnostic_service.update_referral_status(
            "r1", referral.id, VET_1,
            DiagnosticReferralStatusUpdate(status="RESULT_AVAILABLE", result_notes="Negative for FMD."),
        )
        self.assertEqual(step3.status, "RESULT_AVAILABLE")
        self.assertIsNotNone(step3.result_at)
        self.assertEqual(step3.result_notes, "Negative for FMD.")
        # updated_at must actually change across the lifecycle -- this table
        # has no DB trigger to bump it automatically (see escalation/
        # diagnostic service comments), so the service must set it itself.
        self.assertNotEqual(step1.updated_at, step3.updated_at)

    def test_only_the_assigned_vet_may_update_status(self):
        referral = diagnostic_service.request_referral("r1", VET_1, DiagnosticReferralCreate(facility_id=LAB_ID))
        with self.assertRaises(DiagnosticError) as ctx:
            diagnostic_service.update_referral_status(
                "r1", referral.id, VET_2, DiagnosticReferralStatusUpdate(status="SAMPLE_COLLECTED")
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_referral_id_from_a_different_report_is_rejected(self):
        _seed_report(self.fake, "r2", assigned_vet_id=VET_1)
        referral = diagnostic_service.request_referral("r1", VET_1, DiagnosticReferralCreate(facility_id=LAB_ID))
        with self.assertRaises(DiagnosticError) as ctx:
            diagnostic_service.update_referral_status(
                "r2", referral.id, VET_1, DiagnosticReferralStatusUpdate(status="SAMPLE_COLLECTED")
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_referral_visible_on_the_shared_case_detail_for_farmer_and_vet(self):
        diagnostic_service.request_referral("r1", VET_1, DiagnosticReferralCreate(facility_id=LAB_ID))
        for role, uid in (("FARMER", FARMER), ("VETERINARIAN", VET_1)):
            detail = health_report_service.get_report_detail("r1", viewer_role=role, viewer_user_id=uid)
            self.assertEqual(len(detail.diagnostic_referrals), 1)
            self.assertEqual(detail.diagnostic_referrals[0].facility.id, LAB_ID)


class CaseEscalationTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        _seed_base(self.fake)
        _seed_report(self.fake, "r1", assigned_vet_id=VET_1, location_id=LOCATION_ID)  # Alpha District
        _seed_report(self.fake, "r2", assigned_vet_id=VET_1, location_id=LOCATION_ID_2)  # Beta District

    def test_only_the_assigned_vet_may_escalate(self):
        with self.assertRaises(EscalationError) as ctx:
            escalation_service.create_escalation("r1", VET_2, CaseEscalationCreate(reason="Rapid spread"))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_escalation_captures_district_from_the_reports_location(self):
        escalation = escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        self.assertEqual(escalation.district, "Alpha District")
        self.assertEqual(escalation.status, "OPEN")
        self.assertEqual(escalation.escalated_by, VET_1)

    def test_escalation_does_not_touch_the_reports_own_status(self):
        escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        row = health_report_service.get_report_row("r1")
        self.assertEqual(row["status"], "UNDER_REVIEW")  # unchanged by escalating

    def test_unscoped_official_sees_every_escalation(self):
        escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        escalation_service.create_escalation("r2", VET_1, CaseEscalationCreate(reason="Also concerning"))
        items = escalation_service.list_escalations(OFFICIAL_1)
        self.assertEqual(len(items), 2)
        # Non-identifying triage/animal context is denormalized for the queue.
        self.assertTrue(all(item.triage_level == "HIGH" for item in items))

    def test_scoped_official_sees_only_their_district(self):
        escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        escalation_service.create_escalation("r2", VET_1, CaseEscalationCreate(reason="Also concerning"))
        geo_service.set_official_districts(OFFICIAL_1, ["Alpha District"])
        items = escalation_service.list_escalations(OFFICIAL_1)
        self.assertEqual([i.district for i in items], ["Alpha District"])

    def test_status_filter_is_applied(self):
        esc = escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        self.assertEqual(len(escalation_service.list_escalations(OFFICIAL_1, status="OPEN")), 1)
        self.assertEqual(len(escalation_service.list_escalations(OFFICIAL_1, status="RESOLVED")), 0)
        escalation_service.update_escalation_status(
            OFFICIAL_1, esc.id, CaseEscalationStatusUpdate(status="RESOLVED", resolution_notes="Handled locally.")
        )
        self.assertEqual(len(escalation_service.list_escalations(OFFICIAL_1, status="OPEN")), 0)
        self.assertEqual(len(escalation_service.list_escalations(OFFICIAL_1, status="RESOLVED")), 1)

    def test_detail_outside_jurisdiction_is_404_not_403(self):
        esc = escalation_service.create_escalation("r2", VET_1, CaseEscalationCreate(reason="Beta issue"))
        geo_service.set_official_districts(OFFICIAL_1, ["Alpha District"])
        with self.assertRaises(EscalationError) as ctx:
            escalation_service.get_escalation_detail(OFFICIAL_1, esc.id)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_detail_carries_a_non_identifying_report_summary(self):
        esc = escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        detail = escalation_service.get_escalation_detail(OFFICIAL_1, esc.id)
        self.assertIsNotNone(detail.report)
        self.assertEqual(detail.report.id, "r1")
        # ContributingReportSummary carries no reporter name/phone fields.
        self.assertFalse(hasattr(detail.report, "reporter"))
        self.assertFalse(hasattr(detail.report, "phone_number"))

    def test_acknowledge_then_resolve_transition(self):
        esc = escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        acknowledged = escalation_service.update_escalation_status(
            OFFICIAL_1, esc.id, CaseEscalationStatusUpdate(status="ACKNOWLEDGED")
        )
        self.assertEqual(acknowledged.escalation.status, "ACKNOWLEDGED")
        resolved = escalation_service.update_escalation_status(
            OFFICIAL_1, esc.id, CaseEscalationStatusUpdate(status="RESOLVED", resolution_notes="Vaccinated herd.")
        )
        self.assertEqual(resolved.escalation.status, "RESOLVED")
        self.assertEqual(resolved.escalation.resolution_notes, "Vaccinated herd.")
        self.assertNotEqual(acknowledged.escalation.updated_at, resolved.escalation.updated_at)

    def test_updating_status_of_unknown_escalation_is_404(self):
        with self.assertRaises(EscalationError) as ctx:
            escalation_service.update_escalation_status(
                OFFICIAL_1, "ghost", CaseEscalationStatusUpdate(status="ACKNOWLEDGED")
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_escalation_visible_on_the_shared_case_detail_for_farmer_and_vet(self):
        escalation_service.create_escalation("r1", VET_1, CaseEscalationCreate(reason="Rapid spread"))
        for role, uid in (("FARMER", FARMER), ("VETERINARIAN", VET_1)):
            detail = health_report_service.get_report_detail("r1", viewer_role=role, viewer_user_id=uid)
            self.assertEqual(len(detail.escalations), 1)
            self.assertEqual(detail.escalations[0].reason, "Rapid spread")

    def test_never_auto_creates_a_surveillance_alert(self):
        # Escalation is strictly a single-case, human-triggered signal (see
        # escalation_service's own docstring) -- the population-level
        # surveillance_engine is a completely separate mechanism that this
        # module must never reach into.
        # A structural guarantee, not just a behavioural one: the module's
        # own docstring is allowed to *mention* surveillance_engine in prose
        # (explaining why it deliberately doesn't touch it), but the code
        # must never actually import or call into it.
        self.assertNotIn("surveillance_engine", escalation_service.__dict__)
        self.assertFalse(hasattr(escalation_service, "surveillance_engine"))


if __name__ == "__main__":
    unittest.main()
