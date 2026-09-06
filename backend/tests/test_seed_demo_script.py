"""
Regression coverage for scripts/seed_demo_surveillance_data.py.

Audit finding (FINAL BUG-FIX + REQUIREMENTS CORRECTION PASS, verification
sweep): the script pre-dated the address/location rework in
app/models/health_report.py (HealthReportCreate now takes a free-text
`address: AddressInput`, not `location_id`) and had never been updated to
match — every call to `_submit_backdated_report` still built
`HealthReportCreate(location_id=..., ...)`, which raises a pydantic
ValidationError (missing required `address`) the moment it runs against
the current models. This was never caught earlier because the script has
no test coverage at all and, on the live project database, had already
been run successfully once *before* the address-model rework landed (its
output rows are ordinary table rows, so they kept working even after the
script's own source fell out of sync with the current models). Fixed by
having `_submit_backdated_report` take an `address: dict` instead and
resolving it the same way a real submission would.

These tests exercise all three seeding entry points (`seed`,
`seed_broader_scenario`, `seed_synthetic_identities_scenario`) end-to-end
against the in-memory FakeSupabase, so a future model change that breaks
the script's compatibility again fails a test instead of only surfacing
when someone actually runs it against a real database.
"""
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.profile import ProfileCreate  # noqa: E402
from app.services import (  # noqa: E402
    animal_service,
    care_service,
    diagnostic_service,
    escalation_service,
    facility_service,
    geo_service,
    health_report_service,
    herd_service,
    media_service,
    notification_service,
    profile_service,
    surveillance_engine,
    vet_case_service,
)
from scripts import seed_demo_surveillance_data as seed_script  # noqa: E402

# Every service module the three seeding entry points reach transitively
# (directly, or via care_service's animal/herd-existence checks and
# health_report_service's report-detail assembly) -- see each test's
# failure the hard way (an unpatched module falls through to the real
# get_supabase_admin(), which fails fast with a clear Settings/env error
# rather than a confusing network timeout) if one is ever missing here.
_MODULES_USING_SUPABASE_ADMIN = [
    animal_service,
    care_service,
    diagnostic_service,
    escalation_service,
    facility_service,
    geo_service,
    health_report_service,
    herd_service,
    media_service,
    notification_service,
    profile_service,
    surveillance_engine,
    vet_case_service,
]

_ADDRESS = {"village": "Kandukur", "block": "Kandukur Block", "district": "Nellore", "state": "Andhra Pradesh"}


class _BaseTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])

    def _seed_symptoms(self):
        codes = [
            "FEVER", "LETHARGY", "LAMENESS", "DIFFICULTY_BREATHING",
            "COUGHING", "NASAL_DISCHARGE", "WEAKNESS", "VOMITING",
        ]
        self.fake.seed(
            "symptoms",
            [{"id": f"sym-{code.lower()}", "code": code, "category": "GENERAL", "severity_weight": 4} for code in codes],
        )

    def _create_profile(self, role: str) -> str:
        # PHASE 1 (items 3/7/9/10): Vet/Para-Vet/Official now register their
        # coverage explicitly at signup (ProfileCreate's role-specific
        # fields), rather than having it auto-derived from `address` -- see
        # app/models/profile.py's `_check_role_specific_fields`.
        extra: dict = {}
        if role in ("VETERINARIAN", "PARA_VET"):
            extra = {
                "primary_district": _ADDRESS["district"],
                "service_areas": [_ADDRESS["village"]],
                "professional_id_number": f"TEST-{role}-1",
            }
        elif role == "OFFICIAL":
            extra = {
                "primary_district": _ADDRESS["district"],
                "department": "Department of Animal Husbandry",
                "designation": "District Officer",
                "professional_id_number": "TEST-OFFICIAL-1",
            }
        created = profile_service.create_profile(
            f"user-{role.lower()}",
            ProfileCreate(full_name=f"Test {role.title()}", role=role, phone_number="9876543210", address=_ADDRESS, **extra),
        )
        return created.id


class SeedBaseScenarioTestCase(_BaseTestCase):
    """Covers seed() -- the three original alert-triggering scenarios."""

    def setUp(self):
        super().setUp()
        self._seed_symptoms()
        self.farmer_id = self._create_profile("FARMER")

    def test_seed_runs_end_to_end_and_creates_every_report(self):
        # This is the regression check itself: before the fix, this call
        # raised a pydantic ValidationError on the very first report.
        seed_script.seed(self.fake)

        reports = self.fake.tables.get("health_reports", [])
        self.assertEqual(len(reports), 12)  # 4 (cluster) + 3 (mortality) + 1 baseline + 4 (spike)
        self.assertTrue(all(r["reporter_id"] == self.farmer_id for r in reports))

        # Every report resolved to one of the three pre-created demo
        # locations -- never a brand-new, unrelated row.
        demo_villages = {"Demo Village North", "Demo Village East", "Demo Village South"}
        location_ids = {r["location_id"] for r in reports}
        actual_villages = {
            loc["village"] for loc in self.fake.tables["locations"] if loc["id"] in location_ids
        }
        self.assertEqual(actual_villages, demo_villages)

    def test_seed_is_idempotent_for_locations(self):
        seed_script.seed(self.fake)
        seed_script.seed(self.fake)
        # Reports are not deduped (documented script behaviour), but the
        # three demo locations themselves must never be duplicated.
        demo_locations = [l for l in self.fake.tables["locations"] if l["village"].startswith("Demo Village")]
        self.assertEqual(len(demo_locations), 3)


class SeedBroaderScenarioTestCase(_BaseTestCase):
    """Covers seed_broader_scenario() -- everyday volume, animal/herd,
    care records, facilities, and the full case lifecycle."""

    def setUp(self):
        super().setUp()
        self._seed_symptoms()
        self.farmer_id = self._create_profile("FARMER")
        self.vet_id = self._create_profile("VETERINARIAN")
        self.official_id = self._create_profile("OFFICIAL")
        self.para_vet_id = self._create_profile("PARA_VET")
        # Mirrors real usage (scripts/seed_demo_surveillance_data.main() always
        # runs seed() before seed_broader_scenario()): "Demo District" must
        # already exist as a known district (via its locations) before the
        # broader scenario additively extends the vet/official's coverage to
        # include it, or set_vet_districts/set_official_districts reject it
        # as unknown -- same validation a real typo would hit.
        seed_script._get_or_create_locations(self.fake, seed_script.DEMO_LOCATIONS)

    def test_broader_scenario_runs_end_to_end(self):
        seed_script.seed_broader_scenario(self.fake)

        reports = self.fake.tables.get("health_reports", [])
        self.assertEqual(len(reports), 6)

        self.assertEqual(len(self.fake.tables.get("animals", [])), 1)
        self.assertEqual(len(self.fake.tables.get("herds", [])), 1)
        self.assertEqual(len(self.fake.tables.get("facilities", [])), 2)
        self.assertEqual(len(self.fake.tables.get("vaccination_records", [])), 2)
        self.assertEqual(len(self.fake.tables.get("treatment_records", [])), 1)
        self.assertEqual(len(self.fake.tables.get("diagnostic_referrals", [])), 1)
        self.assertEqual(len(self.fake.tables.get("case_escalations", [])), 1)

        # The lifecycle report ends up INVESTIGATING (claimed, never
        # resolved in this scenario) and carries a real risk score/triage.
        lifecycle = next(r for r in reports if "lifecycle demo" in (r.get("description") or ""))
        self.assertEqual(lifecycle["status"], "INVESTIGATING")
        self.assertIsNotNone(lifecycle["animal_id"])

        # Additive district coverage -- the real vet/official now also
        # cover both demo districts, never *only* the demo districts.
        vet_districts = set(geo_service.get_vet_districts(self.vet_id))
        self.assertIn("Demo District", vet_districts)
        self.assertIn("Demo District Two", vet_districts)


class SeedSyntheticIdentitiesScenarioTestCase(_BaseTestCase):
    """Covers seed_synthetic_identities_scenario() -- the 8 new loginable
    [DEMO] accounts and the district-exclusion demonstration."""

    def setUp(self):
        super().setUp()
        self._seed_symptoms()

    def test_synthetic_identities_scenario_runs_end_to_end(self):
        seed_script.seed_synthetic_identities_scenario(self.fake)

        profiles = self.fake.tables.get("profiles", [])
        demo_profiles = [p for p in profiles if p["full_name"].startswith("[DEMO]")]
        self.assertEqual(len(demo_profiles), 8)
        self.assertEqual({p["role"] for p in demo_profiles}, {"FARMER", "VETERINARIAN", "OFFICIAL", "PARA_VET"})

        # Every synthetic identity is genuinely loginable: a real fake-auth
        # user was created for each (never just a bare profile row).
        auth_emails = {u.email for u in self.fake.auth.admin.list_users()}
        for _, email, *_rest in seed_script.SYNTHETIC_IDENTITIES:
            self.assertIn(email, auth_emails)

        reports = [r for r in self.fake.tables.get("health_reports", []) if "district-exclusion" in (r.get("description") or "") or "Demo District Three" in (r.get("description") or "")]
        self.assertEqual(len(reports), 3)

        # The district-exclusion demo report goes through request -> claim
        # -> resolve, ending RESOLVED.
        exclusion_report = next(r for r in reports if "district-exclusion" in (r.get("description") or ""))
        self.assertEqual(exclusion_report["status"], "RESOLVED")

    def test_synthetic_identities_scenario_is_idempotent(self):
        seed_script.seed_synthetic_identities_scenario(self.fake)
        seed_script.seed_synthetic_identities_scenario(self.fake)
        demo_profiles = [p for p in self.fake.tables["profiles"] if p["full_name"].startswith("[DEMO]")]
        self.assertEqual(len(demo_profiles), 8)  # reused by full_name, never duplicated
        reports = [r for r in self.fake.tables["health_reports"] if "district-exclusion" in (r.get("description") or "")]
        self.assertEqual(len(reports), 1)  # skipped on the second run


if __name__ == "__main__":
    unittest.main()
