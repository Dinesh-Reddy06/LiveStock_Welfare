"""
Photo/video evidence for a health report, stored in the private
`report-media` Supabase Storage bucket (see the migration that created it).

Design, matching the rest of this backend:
  - The bucket is private and nothing talks to Storage directly from the
    frontend — every upload and every read goes through this backend using
    the service_role client, the same "enforce authorization in Python, not
    RLS/bucket policies" approach used for every table.
  - Downloads are never a stable public URL: list_media_for_report() mints a
    short-lived signed URL on every call, scoped only to callers the router
    has already authorized to see the report at all.
  - Ownership: a farmer may only upload to / delete from their own report.
    There's no separate `uploaded_by` column on `report_media` — ownership
    is derived via report_media.report_id -> health_reports.reporter_id,
    which is sufficient since only farmers ever upload.
"""
import mimetypes
import uuid
from typing import List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.media import ALLOWED_CONTENT_TYPES, MAX_FILE_SIZE_BYTES, MediaOut

BUCKET = "report-media"
SIGNED_URL_TTL_SECONDS = 600  # 10 minutes — long enough to view/load a page


class MediaError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _get_report_owner(report_id: str) -> Optional[str]:
    supabase = get_supabase_admin()
    result = (
        supabase.table("health_reports").select("reporter_id").eq("id", report_id).maybe_single().execute()
    )
    return result.data["reporter_id"] if result and result.data else None


def _signed_url(storage_path: str) -> str:
    supabase = get_supabase_admin()
    response = supabase.storage.from_(BUCKET).create_signed_url(storage_path, SIGNED_URL_TTL_SECONDS)
    # storage3's response shape has varied by version — handle both a dict
    # keyed by "signedURL"/"signed_url" and an attribute-style object, and
    # fall back to raising a clear error rather than silently returning a
    # broken link.
    url = None
    if isinstance(response, dict):
        url = response.get("signedURL") or response.get("signed_url") or response.get("signedUrl")
    else:
        url = getattr(response, "signed_url", None) or getattr(response, "signedURL", None)
    if not url:
        raise MediaError(500, "Could not generate a media access link.")
    return url


def upload_media(report_id: str, farmer_id: str, filename: str, content_type: str, file_bytes: bytes) -> MediaOut:
    owner_id = _get_report_owner(report_id)
    if owner_id is None:
        raise MediaError(404, "Health report not found.")
    if owner_id != farmer_id:
        raise MediaError(404, "Health report not found.")

    media_type = ALLOWED_CONTENT_TYPES.get(content_type)
    if media_type is None:
        raise MediaError(
            415,
            f"Unsupported file type '{content_type}'. Allowed: "
            f"{', '.join(sorted(ALLOWED_CONTENT_TYPES))}.",
        )
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise MediaError(413, f"File is too large (max {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB).")
    if not file_bytes:
        raise MediaError(422, "Uploaded file is empty.")

    extension = mimetypes.guess_extension(content_type) or ""
    storage_path = f"{report_id}/{uuid.uuid4()}{extension}"

    supabase = get_supabase_admin()
    try:
        supabase.storage.from_(BUCKET).upload(
            path=storage_path,
            file=file_bytes,
            file_options={"content-type": content_type},
        )
    except Exception as exc:  # noqa: BLE001 - surface any storage-layer failure clearly
        raise MediaError(500, f"Failed to upload file: {exc}") from exc

    insert_result = (
        supabase.table("report_media")
        .insert({"report_id": report_id, "storage_path": storage_path, "media_type": media_type})
        .execute()
    )
    if not insert_result.data:
        raise MediaError(500, "Failed to record uploaded media.")
    row = insert_result.data[0]

    return MediaOut(
        id=row["id"],
        media_type=row["media_type"],
        url=_signed_url(storage_path),
        uploaded_at=row["uploaded_at"],
    )


def list_media_for_report(report_id: str) -> List[MediaOut]:
    """No authorization check here by design — callers (health_report_service
    and the media router) must confirm the requester is allowed to view the
    report itself before calling this."""
    supabase = get_supabase_admin()
    result = (
        supabase.table("report_media")
        .select("id,storage_path,media_type,uploaded_at")
        .eq("report_id", report_id)
        .order("uploaded_at", desc=True)
        .execute()
    )
    return [
        MediaOut(
            id=row["id"],
            media_type=row["media_type"],
            url=_signed_url(row["storage_path"]),
            uploaded_at=row["uploaded_at"],
        )
        for row in (result.data or [])
    ]


def delete_media(media_id: str, farmer_id: str) -> None:
    supabase = get_supabase_admin()
    media_row = (
        supabase.table("report_media")
        .select("id,report_id,storage_path")
        .eq("id", media_id)
        .maybe_single()
        .execute()
    )
    if not media_row or not media_row.data:
        raise MediaError(404, "Media not found.")

    owner_id = _get_report_owner(media_row.data["report_id"])
    if owner_id != farmer_id:
        raise MediaError(404, "Media not found.")

    supabase.storage.from_(BUCKET).remove([media_row.data["storage_path"]])
    supabase.table("report_media").delete().eq("id", media_id).execute()
