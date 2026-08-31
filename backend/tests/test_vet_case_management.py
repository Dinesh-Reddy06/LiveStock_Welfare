"""
Service-layer tests for Vet Assistance & Case Management, exercised against
the in-memory FakeSupabase client (see fake_supabase.py) since the real
`supabase`/`fastapi` packages cannot be installed in this sandbox (no
network egress). These tests import the real service modules and only
monkeypatch `get_supabase_admin()` — the authorization rules, race-condition
guard, and phone-number gating logic under test are the actual production
code, not a re-implementation of it.
"""
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.health_report import CaseStatusUpdate  # noqa: E402
from app.services import (  # noqa: E402
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    media_service,
    profile_service,
    vet_case_service,
)
from app.services.health_report_service import HealthReportError  # noqa: E402
from app.services.vet_case_service import VetCaseError  # noqa: E402

# Each service module did `from app.core.supabase_client import
# get_supabase_admin`, which binds its own local name at import time — so
# patching app.core.supabase_client.get_supabase_admin alone would not
# reach these modules' already-bound references. Patch every module's own
# copy instead. geo_service is included because vet_case_service.list_cases
# (Phase 6) now calls into it for district-scoping. diagnostic_service/
# escalation_service are included because health_report_service.
# build_report_detail (MAJOR PHASE 1) now always queries both to populate
# HealthReportDetail.diagnostic_referrals/escalations.
_MODULES_USING_SUPABASE_ADMIN = [
    diagnostic_service,
    escalation_service,
    health_report_service,
    media_service,
    profile_service,
    vet_case_service,
    geo_service,
]


FARMER_A = "farmer-a"
FARMER_B = "farmer-b"
VET_1 = "vet-1"
VET_2 = "vet-2"
LOCATION_ID = "loc-1"


def _seed_common(fake: FakeSupabase):
    fake.seed(
        "profiles",
        [
            {"id": FARMER_A, "full_name": "Farmer A", "role": "FARMER", "preferred_language": "en",
             "location_id": LOCATION_ID, "phone_number": "9876500001"},
            {"id": FARMER_B, "full_name": "Farmer B", "role": "FARMER", "preferred_language": "en",
             "location_id": LOCATION_ID, "phone_number": None},
            {"id": VET_1, "full_name": "Dr. Vet One", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": VET_2, "full_name": "Dr. Vet Two", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
        ],
    )
    fake.seed(
        "locations",
        [{"id": LOCATION_ID, "village": "Testville", "block": "Testblock", "district": "Test District",
          "state": "Test State"}],
    )
    fake.seed(
        "symptoms",
        [
            {"id": "s1", "code": "FEVER", "category": "GENERAL", "severity_weight": 3},
            {"id": "s2", "code": "LETHARGY", "category": "GENERAL", "severity_weight": 2},
        ],
    )


def _seed_report(fake: FakeSupabase, reporter_id: str, status: str = "NEW", assigned_vet_id=None, report_id="r1"):
    fake.seed(
        "health_reports",
        [
            {
                "id": report_id,
                "reporter_id": reporter_id,
                "animal_id": None,
                "herd_id": None,
                "location_id": LOCATION_ID,
                "animal_type": "CATTLE",
                "affected_count": 2,
                "death_count": 0,
                "condition_trend": "STABLE",
                "description": "Test report",
                "triage_level": "MEDIUM",
                "risk_score": 25.0,
                "status": status,
                "assigned_vet_id": assigned_vet_id,
                "created_at": "2026-08-01T00:00:00+00:00",
                "updated_at": "2026-08-01T00:00:00+00:00",
            }
        ],
    )
    fake.seed(
        "report_symptoms",
        [{"id": "rs1", "report_id": report_id, "symptom_id": "s1"}],
    )
    return report_id


class VetCaseManagementTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        _seed_common(self.fake)
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for patch in self._patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in self._patches])

    # -- visibility / authorization ----------------------------------------

    def test_reporter_can_view_own_new_report(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        detail = health_report_service.get_report_detail("r1", viewer_role="FARMER", viewer_user_id=FARMER_A)
        self.assertEqual(detail.status, "NEW")
        self.assertEqual(detail.reporter.phone_number, "9876500001")  # owner sees their own phone

    def test_other_farmer_cannot_view_report(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.get_report_detail("r1", viewer_role="FARMER", viewer_user_id=FARMER_B)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_vet_cannot_view_new_unrequested_report(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.get_report_detail("r1", viewer_role="VETERINARIAN", viewer_user_id=VET_1)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_vet_can_view_unclaimed_under_review_case_but_no_phone(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW")
        detail = health_report_service.get_report_detail("r1", viewer_role="VETERINARIAN", viewer_user_id=VET_1)
        self.assertEqual(detail.status, "UNDER_REVIEW")
        self.assertIsNone(detail.reporter.phone_number)  # not yet claimed -> no phone

    def test_vet_sees_phone_only_after_claiming(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW")
        vet_case_service.claim_case("r1", VET_1)
        detail = health_report_service.get_report_detail("r1", viewer_role="VETERINARIAN", viewer_user_id=VET_1)
        self.assertEqual(detail.reporter.phone_number, "9876500001")

    def test_other_vet_cannot_view_claimed_case(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW", assigned_vet_id=VET_1)
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.get_report_detail("r1", viewer_role="VETERINARIAN", viewer_user_id=VET_2)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_official_role_denied(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW")
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.get_report_detail("r1", viewer_role="OFFICIAL", viewer_user_id="off-1")
        self.assertEqual(ctx.exception.status_code, 404)

    # -- request assistance ---------------------------------------------

    def test_request_assistance_available_regardless_of_triage_level(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        self.fake.tables["health_reports"][0]["triage_level"] = "LOW"
        detail = health_report_service.request_assistance("r1", FARMER_A)
        self.assertEqual(detail.status, "UNDER_REVIEW")
        updates = self.fake.tables["case_updates"]
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["status"], "UNDER_REVIEW")

    def test_request_assistance_idempotent(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        health_report_service.request_assistance("r1", FARMER_A)
        health_report_service.request_assistance("r1", FARMER_A)  # repeat click
        self.assertEqual(self.fake.tables["health_reports"][0]["status"], "UNDER_REVIEW")
        self.assertEqual(len(self.fake.tables["case_updates"]), 1)  # no duplicate row

    def test_request_assistance_rejects_non_owner(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.request_assistance("r1", FARMER_B)
        self.assertEqual(ctx.exception.status_code, 404)

    # -- claim / race condition ------------------------------------------

    def test_claim_case_success(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW")
        detail = vet_case_service.claim_case("r1", VET_1)
        self.assertEqual(detail.status, "INVESTIGATING")
        self.assertEqual(detail.assigned_vet_id, VET_1)
        statuses = [u.status for u in detail.case_updates]
        self.assertIn("INVESTIGATING", statuses)

    def test_claim_case_race_condition_second_vet_gets_409(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW")
        vet_case_service.claim_case("r1", VET_1)
        with self.assertRaises(VetCaseError) as ctx:
            vet_case_service.claim_case("r1", VET_2)
        self.assertEqual(ctx.exception.status_code, 409)

    def test_claim_case_not_found(self):
        with self.assertRaises(VetCaseError) as ctx:
            vet_case_service.claim_case("nonexistent", VET_1)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_claim_case_rejects_new_status(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        with self.assertRaises(VetCaseError) as ctx:
            vet_case_service.claim_case("r1", VET_1)
        self.assertEqual(ctx.exception.status_code, 409)

    # -- status update ----------------------------------------------------

    def test_update_status_by_assigned_vet(self):
        _seed_report(self.fake, FARMER_A, status="INVESTIGATING", assigned_vet_id=VET_1)
        detail = vet_case_service.update_status("r1", VET_1, CaseStatusUpdate(status="RESOLVED", notes="All good"))
        self.assertEqual(detail.status, "RESOLVED")

    def test_update_status_rejects_wrong_vet(self):
        _seed_report(self.fake, FARMER_A, status="INVESTIGATING", assigned_vet_id=VET_1)
        with self.assertRaises(VetCaseError) as ctx:
            vet_case_service.update_status("r1", VET_2, CaseStatusUpdate(status="RESOLVED"))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_case_status_update_model_rejects_invalid_status(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            CaseStatusUpdate(status="NEW")

    # -- vet case list / prioritization -----------------------------------

    def test_list_cases_includes_unclaimed_and_own_claimed(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW", report_id="r1")
        _seed_report(self.fake, FARMER_B, status="INVESTIGATING", assigned_vet_id=VET_1, report_id="r2")
        _seed_report(self.fake, FARMER_B, status="INVESTIGATING", assigned_vet_id=VET_2, report_id="r3")
        items = vet_case_service.list_cases(VET_1)
        ids = {item.id for item in items}
        self.assertIn("r1", ids)  # unclaimed, visible to all vets
        self.assertIn("r2", ids)  # claimed by this vet
        self.assertNotIn("r3", ids)  # claimed by a different vet

    def test_list_cases_prioritizes_by_severity(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW", report_id="r1")
        self.fake.tables["health_reports"][0]["triage_level"] = "LOW"
        _seed_report(self.fake, FARMER_B, status="UNDER_REVIEW", report_id="r2")
        self.fake.tables["health_reports"][1]["triage_level"] = "URGENT"
        items = vet_case_service.list_cases(VET_1)
        self.assertEqual(items[0].id, "r2")  # URGENT first

    def test_vet_case_list_item_has_no_phone_field(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW")
        items = vet_case_service.list_cases(VET_1)
        self.assertFalse(hasattr(items[0], "phone_number"))

    # -- media --------------------------------------------------------------

    def test_media_upload_and_list_round_trip(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        media = media_service.upload_media(
            report_id="r1", farmer_id=FARMER_A, filename="cow.jpg",
            content_type="image/jpeg", file_bytes=b"fake-bytes",
        )
        self.assertEqual(media.media_type, "IMAGE")
        self.assertTrue(media.url.startswith("https://fake.local/"))
        listed = media_service.list_media_for_report("r1")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].id, media.id)

    def test_media_upload_rejects_wrong_owner(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        with self.assertRaises(media_service.MediaError) as ctx:
            media_service.upload_media(
                report_id="r1", farmer_id=FARMER_B, filename="x.jpg",
                content_type="image/jpeg", file_bytes=b"data",
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_media_upload_rejects_bad_content_type(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        with self.assertRaises(media_service.MediaError) as ctx:
            media_service.upload_media(
                report_id="r1", farmer_id=FARMER_A, filename="x.exe",
                content_type="application/x-msdownload", file_bytes=b"data",
            )
        self.assertEqual(ctx.exception.status_code, 415)

    def test_media_upload_rejects_oversized_file(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        oversized = b"x" * (16 * 1024 * 1024)
        with self.assertRaises(media_service.MediaError) as ctx:
            media_service.upload_media(
                report_id="r1", farmer_id=FARMER_A, filename="big.mp4",
                content_type="video/mp4", file_bytes=oversized,
            )
        self.assertEqual(ctx.exception.status_code, 413)

    def test_media_delete_by_owner(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        media = media_service.upload_media(
            report_id="r1", farmer_id=FARMER_A, filename="cow.jpg",
            content_type="image/jpeg", file_bytes=b"fake-bytes",
        )
        media_service.delete_media(media.id, FARMER_A)
        self.assertEqual(media_service.list_media_for_report("r1"), [])

    def test_media_delete_rejects_non_owner(self):
        _seed_report(self.fake, FARMER_A, status="NEW")
        media = media_service.upload_media(
            report_id="r1", farmer_id=FARMER_A, filename="cow.jpg",
            content_type="image/jpeg", file_bytes=b"fake-bytes",
        )
        with self.assertRaises(media_service.MediaError) as ctx:
            media_service.delete_media(media.id, FARMER_B)
        self.assertEqual(ctx.exception.status_code, 404)

    # -- media reachable through the report/case detail views (Bug Fix:
    # reconnecting photo/video upload into the health-report workflow) ------

    def test_media_visible_to_reporter_and_authorized_vet_in_report_detail(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW", report_id="r1")
        media_service.upload_media(
            report_id="r1", farmer_id=FARMER_A, filename="cow.jpg",
            content_type="image/jpeg", file_bytes=b"fake-bytes",
        )
        reporter_view = health_report_service.get_report_detail(
            "r1", viewer_role="FARMER", viewer_user_id=FARMER_A
        )
        self.assertEqual(len(reporter_view.media), 1)

        # Unclaimed UNDER_REVIEW case: visible (and its media with it) to any
        # veterinarian, per _can_view.
        vet_view = health_report_service.get_report_detail(
            "r1", viewer_role="VETERINARIAN", viewer_user_id=VET_1
        )
        self.assertEqual(len(vet_view.media), 1)
        self.assertEqual(vet_view.media[0].url, reporter_view.media[0].url)

    def test_media_not_reachable_via_report_detail_for_unauthorized_vet(self):
        _seed_report(self.fake, FARMER_A, status="UNDER_REVIEW", assigned_vet_id=VET_1, report_id="r1")
        media_service.upload_media(
            report_id="r1", farmer_id=FARMER_A, filename="cow.jpg",
            content_type="image/jpeg", file_bytes=b"fake-bytes",
        )
        # A case already claimed by VET_1 is not VET_2's to view — the whole
        # report detail (media included) must stay a 404, not just hide the
        # media list.
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.get_report_detail("r1", viewer_role="VETERINARIAN", viewer_user_id=VET_2)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_report_still_submittable_without_media(self):
        # Bug Fix requirement: uploading media must remain entirely optional.
        _seed_report(self.fake, FARMER_A, status="NEW", report_id="r1")
        self.assertEqual(media_service.list_media_for_report("r1"), [])
        detail = health_report_service.get_report_detail("r1", viewer_role="FARMER", viewer_user_id=FARMER_A)
        self.assertEqual(detail.media, [])


if __name__ == "__main__":
    unittest.main()
