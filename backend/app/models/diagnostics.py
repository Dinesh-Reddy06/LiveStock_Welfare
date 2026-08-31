"""Pydantic schemas for `diagnostic_referrals` (MAJOR PHASE 1, section F).

A simple, understandable 4-step lifecycle, as requested by the brief:

    REQUESTED -> SAMPLE_COLLECTED -> SENT -> RESULT_AVAILABLE

This system never claims to perform real laboratory testing or to integrate
with an actual laboratory — a referral is a coordination/record-keeping
artifact only (who was asked to test what, and what came back), the same
"decision support, not a diagnosis" spirit as the Triage Engine."""
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.facility import FacilityOut

REFERRAL_STATUSES = ("REQUESTED", "SAMPLE_COLLECTED", "SENT", "RESULT_AVAILABLE")
# The status a referral is created with is always REQUESTED — these are the
# only forward transitions a vet can move it through afterwards.
VET_SETTABLE_REFERRAL_STATUSES = ("SAMPLE_COLLECTED", "SENT", "RESULT_AVAILABLE")


class DiagnosticReferralCreate(BaseModel):
    facility_id: str
    sample_type: Optional[str] = Field(default=None, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=1000)


class DiagnosticReferralStatusUpdate(BaseModel):
    status: Literal["SAMPLE_COLLECTED", "SENT", "RESULT_AVAILABLE"]
    # Only meaningful (and only ever shown) once a result actually comes
    # back — set only when transitioning to RESULT_AVAILABLE.
    result_notes: Optional[str] = Field(default=None, max_length=2000)


class DiagnosticReferralOut(BaseModel):
    id: str
    report_id: str
    facility: FacilityOut
    requested_by: str
    requested_by_name: Optional[str] = None
    status: str
    sample_type: Optional[str] = None
    notes: Optional[str] = None
    result_notes: Optional[str] = None
    requested_at: datetime
    sample_collected_at: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    result_at: Optional[datetime] = None
    updated_at: datetime
