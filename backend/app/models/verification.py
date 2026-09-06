"""
PHASE 2 (2026), items 2/3/7: schemas for professional verification
documents and the admin review dashboard.

Documents are never returned to the client as raw bytes or a stored public
URL — VerificationDocumentOut only ever carries metadata (id, document
type, original filename, upload timestamp). Only the ADMIN-only
GET /admin/applications/{profile_id}/documents/{document_id} endpoint ever
touches file content, and even then it's streamed through the backend, not
handed out as a link (see app/services/verification_service.py).
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

DOCUMENT_TYPES = ("GOVERNMENT_ID", "LICENSE_OR_REGISTRATION", "APPOINTMENT_OR_EMPLOYMENT_PROOF", "OTHER")


class VerificationDocumentOut(BaseModel):
    id: str
    document_type: str
    original_filename: Optional[str] = None
    uploaded_at: datetime


class RejectApplicationRequest(BaseModel):
    # item 5: "show rejected status and safe rejection reason if supported"
    # -- optional so an admin can still reject without typing one, but
    # whatever they do type is shown back to the applicant verbatim (never
    # an internal note channel).
    reason: Optional[str] = Field(default=None, max_length=1000)


class ApplicationSummary(BaseModel):
    """One row of the admin verification dashboard's application list
    (item 7): everything an admin needs to review a professional signup
    without opening a second screen, except the documents themselves
    (listed separately — see documents on this same model)."""

    profile_id: str
    full_name: str
    email: Optional[str] = None
    phone_number: Optional[str] = None
    role: str
    status: str
    rejection_reason: Optional[str] = None
    address_district: Optional[str] = None
    address_state: Optional[str] = None
    primary_district: Optional[str] = None
    service_areas: List[str] = Field(default_factory=list)
    department: Optional[str] = None
    designation: Optional[str] = None
    professional_id_number: Optional[str] = None
    documents: List[VerificationDocumentOut] = Field(default_factory=list)
    submitted_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
