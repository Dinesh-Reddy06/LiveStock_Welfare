"""
MAJOR PHASE 1 — Para-Veterinary Worker role, vaccination/treatment records,
and the unified animal/herd health-history timeline.

Same approach as every other service-layer test file in this directory
(FakeSupabase, no real `supabase`/`fastapi` — see fake_supabase.py's own
docstring for why): import the real service modules, monkeypatch
`get_supabase_admin`, and exercise the actual authorization/business logic,
not a re-implementation of it.
"""
import inspect
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # backend/
sys.path.insert(0, "/tmp/pystubs")  # stub `supabase` package for import-only

from tests.fake_supabase import FakeSupabase  # noqa: E402

from app.models.care import TreatmentCreate, VaccinationCreate  # noqa: E402
from app.models.health_report import FieldVisitNoteCreate  # noqa: E402
from app.services import (  # noqa: E402
    animal_service,
    care_service,
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    herd_service,
    history_service,
    media_service,
    para_vet_service,
    profile_service,
)
from app.services.animal_service import AnimalNotFoundError  # noqa: E402
from app.services.care_service import CareRecordError  # noqa: E402
from app.services.health_report_service import HealthReportError  # noqa: E402
from app.services.herd_service import HerdNotFoundError  # noqa: E402

_MODULES_USING_SUPABASE_ADMIN = [
    animal_service,
    care_service,
    diagnostic_service,
    escalation_service,
    geo_service,
    health_report_service,
    herd_service,
    history_service,
    media_service,
    para_vet_service,
    profile_service,
]

FARMER_A = "farmer-a"
FARMER_B = "farmer-b"
VET_1 = "vet-1"
PARA_VET_1 = "paravet-1"
LOCATION_ID = "loc-1"
ANIMAL_ID = "animal-1"
HERD_ID = "herd-1"


def _seed_base(fake: FakeSupabase) -> None:
    fake.seed(
        "profiles",
        [
            {"id": FARMER_A, "full_name": "Farmer A", "role": "FARMER", "preferred_language": "en",
             "location_id": LOCATION_ID, "phone_number": None},
            {"id": FARMER_B, "full_name": "Farmer B", "role": "FARMER", "preferred_language": "en",
             "location_id": LOCATION_ID, "phone_number": None},
            {"id": VET_1, "full_name": "Dr. Vet One", "role": "VETERINARIAN", "preferred_language": "en",
             "location_id": None, "phone_number": None},
            {"id": PARA_VET_1, "full_name": "Para-Vet One", "role": "PARA_VET", "preferred_language": "en",
             "location_id": None, "phone_number": None},
        ],
    )
    fake.seed(
        "locations",
        [{"id": LOCATION_ID, "village": "Testville", "block": "Testblock",
          "district": "Test District", "state": "Test State"}],
    )
    fake.seed(
        "animals",
        [{"id": ANIMAL_ID, "owner_id": FARMER_A, "location_id": LOCATION_ID, "animal_type": "CATTLE",
          "name_or_tag": "Ginger", "date_of_birth": None, "approximate_age_years": 3}],
    )
    fake.seed(
        "herds",
        [{"id": HERD_ID, "owner_id": FARMER_A, "location_id": LOCATION_ID, "animal_type": "GOAT",
          "herd_name": "Home herd", "total_count": 12}],
    )


def _seed_report(fake: FakeSupabase, report_id: str, status: str = "UNDER_REVIEW", assigned_vet_id=None,
                  animal_id=None, herd_id=None):
    fake.seed(
        "health_reports",
        [{"id": report_id, "reporter_id": FARMER_A, "animal_id": animal_id, "herd_id": herd_id,
          "location_id": LOCATION_ID, "animal_type": "CATTLE", "affected_count": 1, "death_count": 0,
          "condition_trend": "STABLE", "description": None, "triage_level": "MEDIUM", "risk_score": 4,
          "status": status, "assigned_vet_id": assigned_vet_id,
          "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}],
    )


class VaccinationModelValidationTests(unittest.TestCase):
    def test_rejects_neither_animal_nor_herd(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            VaccinationCreate(vaccine_name="FMD", vaccination_date="2026-01-01")

    def test_rejects_both_animal_and_herd(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            VaccinationCreate(
                animal_id="a1", herd_id="h1", vaccine_name="FMD", vaccination_date="2026-01-01"
            )


class CareRecordServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        _seed_base(self.fake)

    # -- vaccinations --------------------------------------------------

    def test_vet_and_para_vet_can_both_record_a_vaccination(self):
        for recorder in (VET_1, PARA_VET_1):
            record = care_service.create_vaccination(
                recorder,
                VaccinationCreate(animal_id=ANIMAL_ID, vaccine_name="FMD", vaccination_date="2026-01-15"),
            )
            self.assertEqual(record.administered_by, recorder)
            self.assertEqual(record.animal_id, ANIMAL_ID)

    def test_vaccination_rejects_unknown_animal(self):
        with self.assertRaises(CareRecordError) as ctx:
            care_service.create_vaccination(
                VET_1, VaccinationCreate(animal_id="ghost", vaccine_name="FMD", vaccination_date="2026-01-15")
            )
        self.assertEqual(ctx.exception.status_code, 404)

    def test_farmer_sees_only_their_own_animal_vaccinations(self):
        care_service.create_vaccination(
            VET_1, VaccinationCreate(animal_id=ANIMAL_ID, vaccine_name="FMD", vaccination_date="2026-01-15")
        )
        records = care_service.list_vaccinations_for_animal("FARMER", FARMER_A, ANIMAL_ID)
        self.assertEqual(len(records), 1)
        with self.assertRaises(AnimalNotFoundError):
            care_service.list_vaccinations_for_animal("FARMER", FARMER_B, ANIMAL_ID)

    def test_vet_and_para_vet_can_view_any_animals_vaccinations(self):
        care_service.create_vaccination(
            VET_1, VaccinationCreate(animal_id=ANIMAL_ID, vaccine_name="FMD", vaccination_date="2026-01-15")
        )
        self.assertEqual(len(care_service.list_vaccinations_for_animal("VETERINARIAN", VET_1, ANIMAL_ID)), 1)
        self.assertEqual(len(care_service.list_vaccinations_for_animal("PARA_VET", PARA_VET_1, ANIMAL_ID)), 1)

    def test_official_denied_animal_vaccinations(self):
        with self.assertRaises(AnimalNotFoundError):
            care_service.list_vaccinations_for_animal("OFFICIAL", "official-1", ANIMAL_ID)

    def test_herd_vaccination_round_trip(self):
        care_service.create_vaccination(
            PARA_VET_1, VaccinationCreate(herd_id=HERD_ID, vaccine_name="PPR", vaccination_date="2026-02-01")
        )
        records = care_service.list_vaccinations_for_herd("FARMER", FARMER_A, HERD_ID)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].vaccine_name, "PPR")
        with self.assertRaises(HerdNotFoundError):
            care_service.list_vaccinations_for_herd("FARMER", FARMER_B, HERD_ID)

    # -- treatments ------------------------------------------------------

    def test_treatment_without_report_link_is_allowed(self):
        record = care_service.create_treatment(
            PARA_VET_1, "PARA_VET",
            TreatmentCreate(animal_id=ANIMAL_ID, treatment_date="2026-01-20", treatment_description="Wound dressing"),
        )
        self.assertIsNone(record.related_report_id)
        self.assertEqual(record.provided_by, PARA_VET_1)

    def test_treatment_linked_to_a_report_requires_it_be_viewable(self):
        _seed_report(self.fake, "r1", status="NEW", animal_id=ANIMAL_ID)  # nobody's requested help yet
        with self.assertRaises(CareRecordError) as ctx:
            care_service.create_treatment(
                PARA_VET_1, "PARA_VET",
                TreatmentCreate(
                    animal_id=ANIMAL_ID, related_report_id="r1",
                    treatment_date="2026-01-20", treatment_description="Field first aid",
                ),
            )
        self.assertEqual(ctx.exception.status_code, 404)

        # Once assistance has been requested, a para-vet CAN view (and so
        # link a treatment to) the same case.
        self.fake.tables["health_reports"][0]["status"] = "UNDER_REVIEW"
        record = care_service.create_treatment(
            PARA_VET_1, "PARA_VET",
            TreatmentCreate(
                animal_id=ANIMAL_ID, related_report_id="r1",
                treatment_date="2026-01-20", treatment_description="Field first aid",
            ),
        )
        self.assertEqual(record.related_report_id, "r1")

    # -- unified history ---------------------------------------------------

    def test_animal_history_combines_reports_vaccinations_and_treatments(self):
        _seed_report(self.fake, "r1", status="UNDER_REVIEW", animal_id=ANIMAL_ID)
        care_service.create_vaccination(
            VET_1, VaccinationCreate(animal_id=ANIMAL_ID, vaccine_name="FMD", vaccination_date="2026-01-01")
        )
        care_service.create_treatment(
            VET_1, "VETERINARIAN",
            TreatmentCreate(animal_id=ANIMAL_ID, treatment_date="2026-01-10", treatment_description="Dewormed"),
        )
        history = history_service.get_animal_history("FARMER", FARMER_A, ANIMAL_ID)
        self.assertEqual(history.animal.id, ANIMAL_ID)
        event_types = {e.event_type for e in history.events}
        self.assertEqual(event_types, {"HEALTH_REPORT", "VACCINATION", "TREATMENT"})
        self.assertEqual(len(history.events), 3)

    def test_animal_history_denied_for_non_owning_farmer(self):
        with self.assertRaises(AnimalNotFoundError):
            history_service.get_animal_history("FARMER", FARMER_B, ANIMAL_ID)

    def test_herd_history_available_to_vet(self):
        care_service.create_vaccination(
            VET_1, VaccinationCreate(herd_id=HERD_ID, vaccine_name="PPR", vaccination_date="2026-02-01")
        )
        history = history_service.get_herd_history("VETERINARIAN", VET_1, HERD_ID)
        self.assertEqual(history.herd.id, HERD_ID)
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].event_type, "VACCINATION")


class ParaVetBoundaryTestCase(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSupabase()
        self._patches = [
            unittest.mock.patch.object(module, "get_supabase_admin", return_value=self.fake)
            for module in _MODULES_USING_SUPABASE_ADMIN
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._patches])
        _seed_base(self.fake)

    def test_para_vet_cannot_view_a_report_nobody_has_requested_help_on(self):
        _seed_report(self.fake, "r1", status="NEW")
        with self.assertRaises(HealthReportError) as ctx:
            health_report_service.get_report_detail("r1", viewer_role="PARA_VET", viewer_user_id=PARA_VET_1)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_para_vet_can_view_a_case_once_assistance_is_requested(self):
        _seed_report(self.fake, "r1", status="UNDER_REVIEW")
        detail = health_report_service.get_report_detail("r1", viewer_role="PARA_VET", viewer_user_id=PARA_VET_1)
        self.assertEqual(detail.id, "r1")

    def test_field_visit_note_never_changes_the_reports_own_status(self):
        _seed_report(self.fake, "r1", status="UNDER_REVIEW")
        detail = para_vet_service.add_field_visit_note(
            "r1", PARA_VET_1, FieldVisitNoteCreate(notes="Checked on the herd, looks stable.")
        )
        self.assertEqual(detail.status, "UNDER_REVIEW")  # unchanged — still not INVESTIGATING/RESOLVED
        field_visit_updates = [u for u in detail.case_updates if u.status == "FIELD_VISIT"]
        self.assertEqual(len(field_visit_updates), 1)
        self.assertEqual(field_visit_updates[0].notes, "Checked on the herd, looks stable.")

    def test_field_visit_note_rejected_for_a_case_the_para_vet_cannot_view(self):
        _seed_report(self.fake, "r1", status="NEW")
        with self.assertRaises(HealthReportError) as ctx:
            para_vet_service.add_field_visit_note("r1", PARA_VET_1, FieldVisitNoteCreate(notes="note"))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_field_visit_vaccination_creates_a_real_vaccination_record(self):
        # req #12/#13: a Yes on "vaccination given" during a field visit
        # must show up in the animal's real vaccination history, not just as
        # free-text inside the note.
        _seed_report(self.fake, "r1", status="UNDER_REVIEW", animal_id=ANIMAL_ID)
        para_vet_service.add_field_visit_note(
            "r1",
            PARA_VET_1,
            FieldVisitNoteCreate(
                notes="Field visit — vaccinated during rounds.",
                vaccination_given=True,
                vaccine_name="FMD",
                vaccination_date="2026-03-01",
            ),
        )
        records = care_service.list_vaccinations_for_animal("FARMER", FARMER_A, ANIMAL_ID)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].vaccine_name, "FMD")
        self.assertEqual(records[0].administered_by, PARA_VET_1)

    def test_field_visit_first_aid_creates_a_real_treatment_record(self):
        _seed_report(self.fake, "r1", status="UNDER_REVIEW", animal_id=ANIMAL_ID)
        para_vet_service.add_field_visit_note(
            "r1",
            PARA_VET_1,
            FieldVisitNoteCreate(
                notes="Field visit — bandaged a leg wound.",
                first_aid_given=True,
                first_aid_details="Cleaned and bandaged leg wound",
            ),
        )
        records = care_service.list_treatments_for_animal("FARMER", FARMER_A, ANIMAL_ID)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].treatment_description, "Cleaned and bandaged leg wound")
        self.assertEqual(records[0].related_report_id, "r1")

    def test_field_visit_other_treatment_creates_a_real_treatment_record(self):
        # PHASE 1 (item 9): the third structured field-visit category --
        # "other treatment/intervention" -- alongside vaccination and first
        # aid above, recorded as its own treatment_records row so it shows
        # up in the animal's unified health history.
        _seed_report(self.fake, "r1", status="UNDER_REVIEW", animal_id=ANIMAL_ID)
        para_vet_service.add_field_visit_note(
            "r1",
            PARA_VET_1,
            FieldVisitNoteCreate(
                notes="Field visit — administered deworming dose.",
                other_treatment_given=True,
                other_treatment_details="Administered oral deworming dose",
                other_treatment_date="2026-03-02",
            ),
        )
        records = care_service.list_treatments_for_animal("FARMER", FARMER_A, ANIMAL_ID)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].treatment_description, "Administered oral deworming dose")
        self.assertEqual(records[0].related_report_id, "r1")
        self.assertEqual(str(records[0].treatment_date), "2026-03-02")

    def test_field_visit_first_aid_and_other_treatment_both_recorded_independently(self):
        # The three categories (vaccination/first-aid/other) are independent
        # -- all three given in the same visit must produce three distinct
        # records, not overwrite one another.
        _seed_report(self.fake, "r1", status="UNDER_REVIEW", animal_id=ANIMAL_ID)
        para_vet_service.add_field_visit_note(
            "r1",
            PARA_VET_1,
            FieldVisitNoteCreate(
                notes="Field visit — multiple interventions.",
                vaccination_given=True,
                vaccine_name="FMD",
                first_aid_given=True,
                first_aid_details="Cleaned wound",
                other_treatment_given=True,
                other_treatment_details="Administered deworming dose",
            ),
        )
        treatments = care_service.list_treatments_for_animal("FARMER", FARMER_A, ANIMAL_ID)
        vaccinations = care_service.list_vaccinations_for_animal("FARMER", FARMER_A, ANIMAL_ID)
        self.assertEqual(len(vaccinations), 1)
        self.assertEqual({t.treatment_description for t in treatments}, {"Cleaned wound", "Administered deworming dose"})

    def test_other_treatment_given_without_details_rejected(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            FieldVisitNoteCreate(notes="note", other_treatment_given=True)

    def test_field_visit_note_still_saves_when_report_has_no_animal_or_herd(self):
        # No linked animal/herd -- there's nothing to attach a care record
        # to, so this must not raise; the free-text note is still saved.
        _seed_report(self.fake, "r1", status="UNDER_REVIEW")
        detail = para_vet_service.add_field_visit_note(
            "r1",
            PARA_VET_1,
            FieldVisitNoteCreate(notes="General note", vaccination_given=True, vaccine_name="FMD"),
        )
        self.assertTrue(any(u.status == "FIELD_VISIT" for u in detail.case_updates))

    def test_vaccination_given_without_vaccine_name_rejected(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            FieldVisitNoteCreate(notes="note", vaccination_given=True)

    def test_first_aid_given_without_details_rejected(self):
        from pydantic import ValidationError

        with self.assertRaises(ValidationError):
            FieldVisitNoteCreate(notes="note", first_aid_given=True)

    def test_para_vet_module_has_no_path_to_diagnostics_or_escalation(self):
        # Structural guarantee, not just a behavioural one: serious-case
        # decisions (diagnostic referral, escalation) must be impossible to
        # reach from the para-vet service module at all, per the brief's
        # "do not give para-vets unrestricted authority" requirement.
        source = inspect.getsource(para_vet_service)
        self.assertNotIn("diagnostic_service", source)
        self.assertNotIn("escalation_service", source)
        self.assertNotIn("claim_case", source)
        self.assertNotIn("update_status", source)

    def test_para_vet_case_list_respects_district_scoping_with_unscoped_fallback(self):
        _seed_report(self.fake, "r1", status="UNDER_REVIEW")  # Test District
        self.fake.seed(
            "locations",
            [{"id": "loc-2", "village": "Other Village", "block": None,
              "district": "Other District", "state": "Test State"}],
        )
        _seed_report(self.fake, "r2", status="UNDER_REVIEW")
        self.fake.tables["health_reports"][1]["location_id"] = "loc-2"

        # Unscoped (no configured districts): sees both.
        self.assertEqual(len(para_vet_service.list_cases(PARA_VET_1)), 2)

        # Scoped to "Test District" only: still sees r1 (own district) AND
        # r2 -- PHASE 1 (item 9, "same model as vet"): para_vet_service now
        # shares vet_case_service's location_priority logic verbatim,
        # including its "no local vet/para-vet for this district" fallback
        # (test_geo_routing.py's VetDistrictRoutingTestCase covers this same
        # rule for vets) -- "Other District" has no VETERINARIAN or PARA_VET
        # covering it at all, so it stays visible rather than silently
        # disappearing just because this para-vet happens to be scoped
        # elsewhere. See test_district_covered_by_someone_else_is_excluded
        # below for the case where it IS covered, and correctly excluded.
        geo_service.set_vet_districts(PARA_VET_1, ["Test District"])
        ids = {item.id for item in para_vet_service.list_cases(PARA_VET_1)}
        self.assertEqual(ids, {"r1", "r2"})

    def test_district_covered_by_someone_else_is_excluded(self):
        # The mirror image of the fallback test above: once SOME
        # veterinarian/para-vet covers "Other District", a para-vet scoped
        # to "Test District" must no longer see it (req #8: "outside
        # district: exclude").
        _seed_report(self.fake, "r1", status="UNDER_REVIEW")  # Test District
        self.fake.seed(
            "locations",
            [{"id": "loc-2", "village": "Other Village", "block": None,
              "district": "Other District", "state": "Test State"}],
        )
        _seed_report(self.fake, "r2", status="UNDER_REVIEW")
        self.fake.tables["health_reports"][1]["location_id"] = "loc-2"

        geo_service.set_vet_districts(PARA_VET_1, ["Test District"])
        geo_service.set_vet_districts(VET_1, ["Other District"])
        ids = {item.id for item in para_vet_service.list_cases(PARA_VET_1)}
        self.assertEqual(ids, {"r1"})


if __name__ == "__main__":
    unittest.main()
