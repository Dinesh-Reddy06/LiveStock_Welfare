from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from app.models.animal import AnimalOut
from app.models.diagnostics import DiagnosticReferralOut
from app.models.escalation import CaseEscalationOut
from app.models.herd import HerdOut
from app.models.media import MediaOut
from app.models.reference import LocationOut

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
    location_id: str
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
    trail. See app/services/health_report_service.py:add_field_visit_note."""

    notes: str = Field(min_length=1, max_length=1000)
