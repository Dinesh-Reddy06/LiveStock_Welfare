"""
PHASE 2 (2026), items 2/3/7: professional verification documents and the
admin approve/reject workflow.

Design, matching media_service.py (the existing private-file pattern in
this backend):
  - Documents live in the private `verification-documents` Storage bucket
    (see the migration that created it) -- never a public bucket, and
    nothing here ever mints a public/stable URL. Content is only ever
    served back through get_document_content() below, which the admin
    router streams through the backend after require_admin has already
    authorized the caller -- normal users (including the applicant
    themselves) have no endpoint that returns document bytes at all.
  - No file blobs in the database -- only path/type/filename metadata in
    `verification_documents` (item 3: "Do not store unnecessary file blobs
    in ordinary database rows").
  - Authorization is enforced here/in the router, not via Storage RLS
    policies -- the same "service_role + Python checks" architecture used
    for every table (see app/core/supabase_client.py).
"""
import mimetypes
import uuid
from typing import List, Optional

from app.core import cache
from app.core.supabase_client import get_supabase_admin
from app.models.profile import PROFESSIONAL_ROLES
from app.models.verification import DOCUMENT_TYPES, ApplicationSummary, VerificationDocumentOut
from app.services import geo_service, profile_service

BUCKET = "verification-documents"
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB -- documents/scans, not video evidence
_ALLOWED_CONTENT_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}


class VerificationError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def upload_document(
    profile_id: str, document_type: str, filename: str, content_type: str, file_bytes: bytes
) -> VerificationDocumentOut:
    """The caller may only ever upload to their OWN application -- the
    router passes `current.user_id` as `profile_id`, never a value taken
    from the request body, so there is no way to attach a document to
    someone else's application."""
    supabase = get_supabase_admin()
    profile_row = supabase.table("profiles").select("role").eq("id", profile_id).maybe_single().execute()
    if not profile_row or not profile_row.data:
        raise VerificationError(404, "Profile not found.")
    if profile_row.data["role"] not in PROFESSIONAL_ROLES:
        raise VerificationError(422, "Only VETERINARIAN/PARA_VET/OFFICIAL accounts submit verification documents.")

    if document_type not in DOCUMENT_TYPES:
        raise VerificationError(422, f"document_type must be one of {DOCUMENT_TYPES}.")
    if content_type not in _ALLOWED_CONTENT_TYPES:
        raise VerificationError(
            415, f"Unsupported file type '{content_type}'. Allowed: {', '.join(sorted(_ALLOWED_CONTENT_TYPES))}."
        )
    if not file_bytes:
        raise VerificationError(422, "Uploaded file is empty.")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise VerificationError(413, f"File is too large (max {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB).")

    extension = mimetypes.guess_extension(content_type) or ""
    storage_path = f"{profile_id}/{uuid.uuid4()}{extension}"
    try:
        supabase.storage.from_(BUCKET).upload(
            path=storage_path, file=file_bytes, file_options={"content-type": content_type}
        )
    except Exception as exc:  # noqa: BLE001
        raise VerificationError(500, f"Failed to upload file: {exc}") from exc

    insert_result = (
        supabase.table("verification_documents")
        .insert(
            {
                "profile_id": profile_id,
                "document_type": document_type,
                "storage_path": storage_path,
                "original_filename": filename,
            }
        )
        .execute()
    )
    if not insert_result.data:
        raise VerificationError(500, "Failed to record uploaded document.")
    row = insert_result.data[0]
    return VerificationDocumentOut(
        id=row["id"], document_type=row["document_type"], original_filename=row.get("original_filename"),
        uploaded_at=row["uploaded_at"],
    )


def list_documents(profile_id: str) -> List[VerificationDocumentOut]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("verification_documents")
        .select("id,document_type,original_filename,uploaded_at")
        .eq("profile_id", profile_id)
        .order("uploaded_at", desc=True)
        .execute()
    )
    return [
        VerificationDocumentOut(
            id=row["id"], document_type=row["document_type"], original_filename=row.get("original_filename"),
            uploaded_at=row["uploaded_at"],
        )
        for row in (result.data or [])
    ]


def get_document_content(document_id: str) -> tuple[bytes, str, Optional[str]]:
    """ADMIN-only content read (the router enforces require_admin before
    ever calling this) -- returns (file_bytes, storage_path, original_filename)."""
    supabase = get_supabase_admin()
    doc_row = (
        supabase.table("verification_documents")
        .select("storage_path,original_filename")
        .eq("id", document_id)
        .maybe_single()
        .execute()
    )
    if not doc_row or not doc_row.data:
        raise VerificationError(404, "Document not found.")
    storage_path = doc_row.data["storage_path"]
    try:
        content = supabase.storage.from_(BUCKET).download(storage_path)
    except Exception as exc:  # noqa: BLE001
        raise VerificationError(500, f"Failed to read file: {exc}") from exc
    return content, storage_path, doc_row.data.get("original_filename")


def _to_summary(row: dict) -> ApplicationSummary:
    address = geo_service.get_location(row.get("location_id"))
    documents = list_documents(row["id"])
    return ApplicationSummary(
        profile_id=row["id"],
        full_name=row["full_name"],
        email=row.get("email"),
        phone_number=row.get("phone_number"),
        role=row["role"],
        status=row.get("verification_status") or "PENDING",
        rejection_reason=row.get("rejection_reason"),
        address_district=address.district if address else None,
        address_state=address.state if address else None,
        primary_district=geo_service.get_primary_district(row["role"], row["id"]),
        service_areas=geo_service.get_service_area_villages(row["id"]) if row["role"] in ("VETERINARIAN", "PARA_VET") else [],
        department=row.get("department"),
        designation=row.get("designation"),
        professional_id_number=row.get("professional_id_number"),
        documents=documents,
        submitted_at=row.get("created_at"),
        reviewed_at=row.get("reviewed_at"),
    )


def list_applications(status_filter: Optional[str] = None) -> List[ApplicationSummary]:
    """Every profile that ever went through the professional
    registration/verification flow -- i.e. every non-FARMER, non-ADMIN
    profile — optionally narrowed to one status (item 7's admin dashboard
    list). Ordered newest-first so a new PENDING application is easy to
    spot."""
    supabase = get_supabase_admin()
    query = supabase.table("profiles").select("*").in_("role", list(PROFESSIONAL_ROLES))
    if status_filter:
        query = query.eq("verification_status", status_filter)
    result = query.order("created_at", desc=True).execute()
    return [_to_summary(row) for row in (result.data or [])]


def get_application(profile_id: str) -> ApplicationSummary:
    supabase = get_supabase_admin()
    row = supabase.table("profiles").select("*").eq("id", profile_id).maybe_single().execute()
    if not row or not row.data or row.data["role"] not in PROFESSIONAL_ROLES:
        raise VerificationError(404, "Application not found.")
    return _to_summary(row.data)


def _require_pending_application(supabase, profile_id: str) -> dict:
    row = supabase.table("profiles").select("*").eq("id", profile_id).maybe_single().execute()
    if not row or not row.data or row.data["role"] not in PROFESSIONAL_ROLES:
        raise VerificationError(404, "Application not found.")
    return row.data


def approve_application(profile_id: str, admin_id: str) -> ApplicationSummary:
    """item 7: "Approval: set APPROVED and enable correct role access." --
    require_role (app/auth/dependencies.py) already treats APPROVED as a
    normal access-granted status for every role-gated endpoint, so setting
    this one column IS "enabling correct role access"; there's no separate
    per-feature flag to flip."""
    supabase = get_supabase_admin()
    _require_pending_application(supabase, profile_id)
    from datetime import datetime, timezone

    result = (
        supabase.table("profiles")
        .update(
            {
                "verification_status": "APPROVED",
                "rejection_reason": None,
                "reviewed_by": admin_id,
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        .eq("id", profile_id)
        .execute()
    )
    if not result.data:
        raise VerificationError(500, "Failed to approve application.")
    # An approval changes what require_role lets this account do — drop their
    # cached profile so access is granted on their very next request.
    cache.invalidate_profile(profile_id)
    return _to_summary(result.data[0])


def reject_application(profile_id: str, admin_id: str, reason: Optional[str]) -> ApplicationSummary:
    supabase = get_supabase_admin()
    _require_pending_application(supabase, profile_id)
    from datetime import datetime, timezone

    result = (
        supabase.table("profiles")
        .update(
            {
                "verification_status": "REJECTED",
                "rejection_reason": (reason or "").strip() or None,
                "reviewed_by": admin_id,
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        .eq("id", profile_id)
        .execute()
    )
    if not result.data:
        raise VerificationError(500, "Failed to reject application.")
    # Same reason as approve_application: the cached profile still says
    # PENDING, and require_role reads that.
    cache.invalidate_profile(profile_id)
    return _to_summary(result.data[0])
