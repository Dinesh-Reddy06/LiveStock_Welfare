"""Pydantic schemas for `case_escalations` (MAJOR PHASE 1, section G).

A minimal, auditable "this case needs official attention" flag layered on
top of existing Vet Case Management — deliberately not a parallel case
system. `district` is captured at escalation time from the report's own
location, the same district-text shape `vet_service_areas`/
`official_jurisdictions` already use (see app/services/geo_service.py), so
official jurisdiction scoping applies with no new geography concept."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.reference import LocationOut
from app.models.surveillance import ContributingReportSummary

ESCALATION_STATUSES = ("OPEN", "ACKNOWLEDGED", "RESOLVED")


class CaseEscalationCreate(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


class CaseEscalationStatusUpdate(BaseModel):
    status: Literal["ACKNOWLEDGED", "RESOLVED"]
    resolution_notes: Optional[str] = Field(default=None, max_length=1000)


class CaseEscalationOut(BaseModel):
    id: str
    report_id: str
    escalated_by: str
    escalated_by_name: Optional[str] = None
    district: str
    reason: str
    status: str
    resolution_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class CaseEscalationListItem(CaseEscalationOut):
    """Row shape for an official's escalation queue (GET
    /official/escalations) — carries just enough report context (severity,
    animal type, location) to triage without exposing the reporting
    farmer's identity, the same non-identifying pattern already used for
    AlertListItem/ContributingReportSummary."""

    location: Optional[LocationOut] = None
    triage_level: Optional[str] = None
    animal_type: Optional[str] = None


class CaseEscalationDetail(BaseModel):
    """GET /official/escalations/{id} — the escalation plus a
    non-identifying summary of the report it's about. Deliberately reuses
    ContributingReportSummary (already carries no reporter identity/contact
    fields) rather than the full HealthReportDetail an official is never
    shown."""

    escalation: CaseEscalationOut
    report: Optional[ContributingReportSummary] = None
    location: Optional[LocationOut] = None
