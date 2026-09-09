from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.models.animal import AnimalOut
from app.models.diagnostics import DiagnosticReferralOut
from app.models.escalation import CaseEscalationOut
from app.models.herd import HerdOut
from app.models.media import MediaOut
from app.models.reference import AddressInput, LocationOut

ANIMAL_TYPES = ("CATTLE", "BUFFALO", "GOAT", "SHEEP", "POULTRY", "OTHER")
CONDITION_TRENDS = ("IMPROVING", "STABLE", "WORSENING", "UNKNOWN")

# Matches health_reports_status_check exactly. Vet Assistance & Case
# Management (this phase) reuses these four existing values rather than
# adding a separate "case status" column/enum:
#   NEW          -> report filed, no assistance requested yet
#   UNDER_REVIEW -> farmer requested veterinary assistance ("Pending")
#   INVESTIGATING-> a vet has claimed the case ("In progress")
#   RESOLVED     -> the claiming vet marked it resolved
# The frontend presents farmer-friendly labels on top of these, the same
# pattern already used for triage_level (see UrgencyBadge.tsx).
REPORT_STATUSES = ("NEW", "UNDER_REVIEW", "INVESTIGATING", "RESOLVED")
VET_SETTABLE_STATUSES = ("INVESTIGATING", "RESOLVED")


class HealthReportCreate(BaseModel):
    animal_type: str
    affected_count: int = Field(ge=1)
    death_count: int = Field(ge=0, default=0)
    # FINAL BUG-FIX pass, req #3/#6: the INCIDENT location, entered fresh for
    # this report — completely independent of the farmer's saved profile
    # address (the frontend may prefill from it as a convenience, but this is
    # never a dropdown of anyone else's address, and changing this report's
    # location never touches the profile). See health_report_service
    # .submit_health_report, which creates a dedicated `locations` row for
    # this report alone.
    address: AddressInput
    # Per the approved Phase 0 decision: a report may reference an animal OR
    # a herd, or neither — but never both. Matches health_reports_check1.
    animal_id: Optional[str] = None
    herd_id: Optional[str] = None
    symptom_ids: List[str] = Field(default_factory=list, min_length=1)
    condition_trend: Optional[str] = None
    description: Optional[str] = Field(default=None, max_length=2000)
    symptoms_started_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _check_business_rules(self) -> "HealthReportCreate":
        if self.animal_id and self.herd_id:
            raise ValueError("A report may reference an animal or a herd, but not both.")
        if self.death_count > self.affected_count:
            raise ValueError("death_count cannot exceed affected_count.")
        if self.animal_type not in ANIMAL_TYPES:
            raise ValueError(f"animal_type must be one of {ANIMAL_TYPES}")
        if self.condition_trend is not None and self.condition_trend not in CONDITION_TRENDS:
            raise ValueError(f"condition_trend must be one of {CONDITION_TRENDS}")
        return self


class TriageResult(BaseModel):
    triage_level: str
    risk_score: float
    reasons: List[str]
    guidance: str


class HealthReportResponse(BaseModel):
    id: str
    animal_type: str
    affected_count: int
    death_count: int
    status: str
    triage: TriageResult
    created_at: datetime


class HealthReportListItem(BaseModel):
    """Row shape for a farmer's own report list (GET /health-reports/me)."""

    id: str
    animal_type: str
    affected_count: int
    death_count: int
    triage_level: str
    status: str
    assigned_vet_id: Optional[str] = None
    created_at: datetime


class VetCaseListItem(BaseModel):
    """Row shape for a vet's case queue (GET /vet/cases). Deliberately does
    NOT include the farmer's phone number — only the shared detail endpoint
    does, and only once the requesting vet has claimed the case."""

    id: str
    reporter_full_name: str
    animal_type: str
    affected_count: int
    death_count: int
    triage_level: str
    risk_score: float
    status: str
    assigned_to_me: bool
    location: LocationOut
    created_at: datetime
    # How far the case is from the professional's own pinned base, in
    # kilometres. `None` means genuinely unknown — one of the two points has
    # no coordinate — and is never substituted with a large number, because
    # "we don't know" and "it's far" are different claims and only one of
    # them is true. Used to order candidates within an equal priority tier;
    # eligibility is decided by service area, never by distance.
    distance_km: Optional[float] = None


class ReporterContact(BaseModel):
    full_name: str
    # Only populated for the report's own farmer, or a vet who has claimed
    # this specific case — see health_report_service.get_report_detail.
    phone_number: Optional[str] = None


class CaseUpdateOut(BaseModel):
    id: str
    status: str
    notes: Optional[str] = None
    updated_by_role: Optional[str] = None
    created_at: datetime


class HealthReportDetail(BaseModel):
    """Full case detail shared by both the farmer's own report view and the
    vet's case review view — field-level access (currently just the
    reporter's phone number) is decided in the service layer per caller,
    not by having two separate response shapes."""

    id: str
    reporter: ReporterContact
    animal_type: str
    affected_count: int
    death_count: int
    location: LocationOut
    animal: Optional[AnimalOut] = None
    herd: Optional[HerdOut] = None
    symptoms: List[str]
    condition_trend: Optional[str] = None
    description: Optional[str] = None
    triage: TriageResult
    status: str
    assigned_vet_id: Optional[str] = None
    media: List[MediaOut] = Field(default_factory=list)
    case_updates: List[CaseUpdateOut] = Field(default_factory=list)
    # MAJOR PHASE 1: diagnostic referrals and escalations for this case,
    # visible to every authorized viewer (reporter, assigned vet, any
    # para-vet who can view the case) — the same "one connected system"
    # detail view now also carries this context, rather than requiring a
    # separate fetch. Empty lists are the common case; most reports never
    # need either.
    diagnostic_referrals: List[DiagnosticReferralOut] = Field(default_factory=list)
    escalations: List[CaseEscalationOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CaseStatusUpdate(BaseModel):
    """PUT /vet/cases/{id}/status payload. Only the two vet-settable
    statuses are accepted — NEW/UNDER_REVIEW are not reachable this way."""

    status: Literal["INVESTIGATING", "RESOLVED"]
    notes: Optional[str] = Field(default=None, max_length=1000)


class FieldVisitNoteCreate(BaseModel):
    """POST /para-vet/cases/{report_id}/field-visit payload — a para-vet's
    field observation/follow-up note. Recorded as a `case_updates` row with
    status FIELD_VISIT (a value the schema's case_updates_status_check
    already allowed, alongside the four health_reports.status values) —
    it never changes the report's own `status`, only adds to its audit
    trail. See app/services/health_report_service.py:add_field_visit_note.

    FINAL BUG-FIX pass, req #12/#13: alongside the free-text note, a field
    visit can now record structured interventions -- a vaccination given,
    first-aid/bandaging-dressing given, and/or another treatment/
    intervention -- each a plain Yes/No plus the supporting details a real
    vaccination_records/treatment_records row already has (see
    app/models/care.py). This is deliberately NOT a diagnosis: no symptom/
    condition assessment field is added here, only "what was done". When
    any flag is set, health_report_service.add_field_visit_note writes a
    real vaccination_records/treatment_records row (via care_service) so it
    shows up in the animal/herd's health history exactly like a
    vet-recorded one would -- never a second, shadow record.

    PHASE 1 (item 9): added `other_treatment_given` as a third structured
    category alongside vaccination/first-aid ("bandaging/dressing"), so a
    field visit can record vaccination, bandaging/dressing, and any other
    treatment/intervention as three independent, equally-structured Yes/No
    entries -- not folded into the free-text notes."""

    notes: str = Field(min_length=1, max_length=1000)

    vaccination_given: bool = False
    vaccine_name: Optional[str] = Field(default=None, max_length=200)
    vaccination_date: Optional[date] = None
    vaccination_notes: Optional[str] = Field(default=None, max_length=1000)

    # "Bandaging / dressing" in the UI -- the existing first-aid fields
    # already cover this category; kept under their original name so
    # nothing that already reads/writes `first_aid_*` needs to change.
    first_aid_given: bool = False
    first_aid_details: Optional[str] = Field(default=None, max_length=1000)
    first_aid_date: Optional[date] = None

    # PHASE 1 (item 9): "other treatment/intervention" -- anything that
    # isn't a vaccination or bandaging/dressing (e.g. administering an
    # anti-parasitic, fluids, a supportive injection).
    other_treatment_given: bool = False
    other_treatment_details: Optional[str] = Field(default=None, max_length=1000)
    other_treatment_date: Optional[date] = None

    @model_validator(mode="after")
    def _check_intervention_details(self) -> "FieldVisitNoteCreate":
        if self.vaccination_given and not (self.vaccine_name and self.vaccine_name.strip()):
            raise ValueError("vaccine_name is required when vaccination_given is true.")
        if self.first_aid_given and not (self.first_aid_details and self.first_aid_details.strip()):
            raise ValueError("first_aid_details is required when first_aid_given is true.")
        if self.other_treatment_given and not (self.other_treatment_details and self.other_treatment_details.strip()):
            raise ValueError("other_treatment_details is required when other_treatment_given is true.")
        return self
