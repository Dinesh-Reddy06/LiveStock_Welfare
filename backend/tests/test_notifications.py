"""
Service-layer tests for Req #14 (In-app notifications): the notification
inbox itself (notification_service.py), the district-scoped recipient
resolution it's built on (geo_service.recipients_covering_district /
officials_covering_district), and that the workflows wired to create
notifications (claiming a case, escalating one, a brand-new surveillance
alert) actually do so -- exercised against the in-memory FakeSupabase client,
the same pattern used by every other service-layer test in this directory.
"""
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.escalation import CaseEscalationCreate  # noqa: E402
from app.models.health_report import CaseStatusUpdate  # noqa: E402
from app.services import (  # noqa: E402
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    media_service,
    notification_service,
    official_service,
    profile_service,
    surveillance_engine,
    vet_case_service,
)
from app.services.notification_service import NotificationError  # noqa: E402

_MODULES_USING_SUPABASE_ADMIN = [
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    media_service,
    notification_service,
    official_service,
    profile_service,
    surveillance_engine,
    vet_case_service,
]

DISTRICT_A = "Alpha Dt"
DISTRICT_B = "Bravo Dt"
LOC_A = "loc-a"

FARMER = "farmer-1"
VET_SCOPED = "vet-scoped"  # covers DISTRICT_A
VET_UNSCOPED = "vet-unscoped"  # no configured districts
OFFICIAL_SCOPED = "official-a"  # jurisdiction: DISTRICT_A
OFFICIAL_UNSCOPED = "official-b"  # no configured jurisdiction


def _seed_common(fake: FakeSupabase):
    fake.seed(
        "locations",
        [
            {"id": LOC_A, "village": "Alpha Village", "block": None, "district": DISTRICT_A, "state": "AP"},
            {"id": "loc-b", "village": "Bravo Village", "block": None, "district": DISTRICT_B, "state": "AP"},
        ],
    )
    fake.seed(
        "profiles",
        [
            {"id": FARMER, "full_name": "Farmer One", "role": "FARMER", "preferred_language": "en",
             "location_id": LOC_A, "phone_number": "9999900000"},
            {"id": VET_SCOPED, "full_name": "Dr. Scoped", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": VET_UNSCOPED, "full_name": "Dr. Unscoped", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": OFFICIAL_SCOPED, "full_name": "Official A", "role": "OFFICIAL", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": OFFICIAL_UNSCOPED, "full_name": "Official B", "role": "OFFICIAL", "preferred_language": "en",
             "location_id": None, "phone_number": None},
        ],
    )


class _NotificationTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        _seed_common(self.fake)
        self._patches = [
            unittest.mock.patch.object(m, "get_supabase_admin", return_value=self.fake)
            for m in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])


class NotificationServiceTestCase(_NotificationTestCase):
    def test_create_and_list_for_user(self):
        notification_service.create(FARMER, "GENERAL", "Hello", "World")
        items = notification_service.list_for_user(FARMER)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "Hello")
        self.assertFalse(items[0].is_read)

    def test_unknown_type_falls_back_to_general(self):
        notification_service.create(FARMER, "NOT_A_REAL_TYPE", "Hello", "World")
        items = notification_service.list_for_user(FARMER)
        self.assertEqual(items[0].type, "GENERAL")

    def test_list_for_user_never_returns_someone_elses_notifications(self):
        notification_service.create(FARMER, "GENERAL", "For farmer", "...")
        notification_service.create(VET_SCOPED, "GENERAL", "For vet", "...")
        farmer_items = notification_service.list_for_user(FARMER)
        self.assertEqual(len(farmer_items), 1)
        self.assertEqual(farmer_items[0].title, "For farmer")

    def test_unread_count(self):
        notification_service.create(FARMER, "GENERAL", "One", "...")
        notification_service.create(FARMER, "GENERAL", "Two", "...")
        self.assertEqual(notification_service.unread_count(FARMER), 2)

    def test_mark_read_updates_is_read_and_unread_count(self):
        notification_service.create(FARMER, "GENERAL", "One", "...")
        notif_id = notification_service.list_for_user(FARMER)[0].id
        updated = notification_service.mark_read(FARMER, notif_id)
        self.assertTrue(updated.is_read)
        self.assertEqual(notification_service.unread_count(FARMER), 0)

    def test_mark_read_rejects_someone_elses_notification(self):
        notification_service.create(VET_SCOPED, "GENERAL", "Vet's own", "...")
        notif_id = notification_service.list_for_user(VET_SCOPED)[0].id
        with self.assertRaises(NotificationError) as ctx:
            notification_service.mark_read(FARMER, notif_id)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_mark_all_read(self):
        notification_service.create(FARMER, "GENERAL", "One", "...")
        notification_service.create(FARMER, "GENERAL", "Two", "...")
        count = notification_service.mark_all_read(FARMER)
        self.assertEqual(count, 2)
        self.assertEqual(notification_service.unread_count(FARMER), 0)

    def test_create_for_many_dedupes_recipients(self):
        notification_service.create_for_many([FARMER, FARMER, VET_SCOPED], "GENERAL", "Broadcast", "...")
        self.assertEqual(len(notification_service.list_for_user(FARMER)), 1)
        self.assertEqual(len(notification_service.list_for_user(VET_SCOPED)), 1)


class DistrictRecipientResolutionTestCase(_NotificationTestCase):
    def test_scoped_vet_included_when_district_matches(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        recipients = geo_service.recipients_covering_district("VETERINARIAN", DISTRICT_A)
        self.assertIn(VET_SCOPED, recipients)

    def test_scoped_vet_excluded_when_district_does_not_match_but_someone_covers_it(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        # A real seeded VETERINARIAN profile that genuinely covers
        # DISTRICT_B -- so the "uncovered district falls back to everyone"
        # rule does NOT apply here, and VET_SCOPED (who only covers
        # DISTRICT_A) must be excluded from DISTRICT_B's recipients.
        self.fake.seed(
            "profiles",
            [{"id": "vet-elsewhere", "full_name": "Dr. Elsewhere", "role": "VETERINARIAN",
              "preferred_language": "en", "location_id": None, "phone_number": None}],
        )
        geo_service.set_vet_districts("vet-elsewhere", [DISTRICT_B])
        recipients = geo_service.recipients_covering_district("VETERINARIAN", DISTRICT_B)
        self.assertNotIn(VET_SCOPED, recipients)
        self.assertIn("vet-elsewhere", recipients)

    def test_unscoped_vet_always_included(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        # VET_UNSCOPED never configures any district -> unscoped -> included
        # regardless of which district is being notified.
        recipients = geo_service.recipients_covering_district("VETERINARIAN", DISTRICT_A)
        self.assertIn(VET_UNSCOPED, recipients)

    def test_uncovered_district_falls_back_to_everyone_of_that_role(self):
        # Nobody has configured ANY service area yet -- a district-targeted
        # notification must still reach every vet rather than nobody.
        recipients = geo_service.recipients_covering_district("VETERINARIAN", DISTRICT_A)
        self.assertEqual(set(recipients), {VET_SCOPED, VET_UNSCOPED})

    def test_officials_covering_district_same_fallback_shape(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        recipients = geo_service.officials_covering_district(DISTRICT_A)
        self.assertIn(OFFICIAL_SCOPED, recipients)
        self.assertIn(OFFICIAL_UNSCOPED, recipients)  # unscoped -> always included

    def test_district_for_location(self):
        self.assertEqual(geo_service.district_for_location(LOC_A), DISTRICT_A)
        self.assertIsNone(geo_service.district_for_location(None))
        self.assertIsNone(geo_service.district_for_location("does-not-exist"))


class WorkflowNotificationWiringTestCase(_NotificationTestCase):
    """Confirms the actual call sites (not just notification_service itself)
    create the right notification for the right person."""

    def _seed_under_review_case(self, report_id="report-1"):
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": report_id,
                    "reporter_id": FARMER,
                    "animal_id": None,
                    "herd_id": None,
                    "location_id": LOC_A,
                    "animal_type": "CATTLE",
                    "affected_count": 2,
                    "death_count": 0,
                    "condition_trend": "STABLE",
                    "description": "test",
                    "triage_level": "MEDIUM",
                    "risk_score": 25.0,
                    "status": "UNDER_REVIEW",
                    "assigned_vet_id": None,
                    "created_at": "2026-08-01T00:00:00+00:00",
                    "updated_at": "2026-08-01T00:00:00+00:00",
                }
            ],
        )
        return report_id

    def test_claiming_a_case_notifies_the_farmer(self):
        report_id = self._seed_under_review_case()
        vet_case_service.claim_case(report_id, VET_SCOPED)
        items = notification_service.list_for_user(FARMER)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].related_report_id, report_id)

    def test_resolving_a_case_notifies_the_farmer(self):
        report_id = self._seed_under_review_case()
        vet_case_service.claim_case(report_id, VET_SCOPED)
        vet_case_service.update_status(report_id, VET_SCOPED, CaseStatusUpdate(status="RESOLVED"))
        items = notification_service.list_for_user(FARMER)
        self.assertEqual(len(items), 2)  # claim + resolve
        self.assertIn("resolved", items[0].message.lower())

    def test_requesting_assistance_notifies_vets_covering_the_district(self):
        geo_service.set_vet_districts(VET_SCOPED, [DISTRICT_A])
        self.fake.seed(
            "health_reports",
            [
                {
                    "id": "report-2", "reporter_id": FARMER, "animal_id": None, "herd_id": None,
                    "location_id": LOC_A, "animal_type": "CATTLE", "affected_count": 1, "death_count": 0,
                    "condition_trend": "STABLE", "description": None, "triage_level": "LOW", "risk_score": 5.0,
                    "status": "NEW", "assigned_vet_id": None,
                    "created_at": "2026-08-01T00:00:00+00:00", "updated_at": "2026-08-01T00:00:00+00:00",
                }
            ],
        )
        health_report_service.request_assistance("report-2", FARMER)
        self.assertEqual(len(notification_service.list_for_user(VET_SCOPED)), 1)

    def test_escalation_notifies_officials_covering_district(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        report_id = self._seed_under_review_case("report-3")
        vet_case_service.claim_case(report_id, VET_SCOPED)
        escalation_service.create_escalation(report_id, VET_SCOPED, CaseEscalationCreate(reason="Needs official attention"))
        officials_notified = notification_service.list_for_user(OFFICIAL_SCOPED)
        self.assertEqual(len(officials_notified), 1)
        self.assertEqual(officials_notified[0].related_report_id, report_id)

    def test_new_alert_notifies_officials_but_refresh_does_not_renotify(self):
        geo_service.set_official_districts(OFFICIAL_SCOPED, [DISTRICT_A])
        from datetime import datetime, timedelta, timezone

        def _iso(days_ago=0):
            return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()

        # A steady older baseline at this location (outside the 14-day
        # cluster window, but inside the 21-day increase baseline window)
        # so the 3 recent reports below don't *also* trip
        # UNUSUAL_INCREASE -- this scenario is isolating SYMPTOM_CLUSTER
        # specifically, one alert_type at a time.
        baseline_reports = []
        for i in range(5):
            baseline_reports.append(
                {
                    "id": f"baseline-report-{i}", "reporter_id": FARMER, "animal_id": None, "herd_id": None,
                    "location_id": LOC_A, "animal_type": "CATTLE", "affected_count": 1, "death_count": 0,
                    "condition_trend": "STABLE", "description": None, "triage_level": "LOW", "risk_score": 5.0,
                    "status": "RESOLVED", "assigned_vet_id": None, "created_at": _iso(20),
                }
            )
        self.fake.seed("health_reports", baseline_reports)

        # Three reports sharing a symptom at the same location, each from a
        # DIFFERENT household -> a fresh SYMPTOM_CLUSTER alert. The community
        # engine counts independent reporters, not reports, so three reports
        # from one farmer would (correctly) produce no alert at all here.
        self.fake.seed("symptoms", [{"id": "sym-fever", "code": "FEVER", "category": "general", "severity_weight": 3}])
        reports = []
        for i in range(3):
            rid = f"cluster-report-{i}"
            reports.append(
                {
                    "id": rid, "reporter_id": f"{FARMER}-{i}", "animal_id": None, "herd_id": None,
                    "location_id": LOC_A, "animal_type": "CATTLE", "affected_count": 2, "death_count": 0,
                    "condition_trend": "STABLE", "description": None, "triage_level": "MEDIUM", "risk_score": 20.0,
                    "status": "NEW", "assigned_vet_id": None, "created_at": _iso(1),
                }
            )
        self.fake.seed("health_reports", reports)
        for r in reports:
            self.fake.seed("report_symptoms", [{"report_id": r["id"], "symptom_id": "sym-fever"}])

        surveillance_engine.run_detection(location_id=LOC_A)
        self.assertEqual(len(notification_service.list_for_user(OFFICIAL_SCOPED)), 1)

        # Running detection again refreshes the SAME alert (no new report
        # added) -- must not create a second notification for it.
        surveillance_engine.run_detection(location_id=LOC_A)
        self.assertEqual(len(notification_service.list_for_user(OFFICIAL_SCOPED)), 1)


if __name__ == "__main__":
    unittest.main()
