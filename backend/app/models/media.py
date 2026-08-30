"""
Pydantic schemas for `report_media`, plus the upload constraints enforced by
media_service.py.

Files are never served directly from the storage bucket URL — the bucket is
private, and the backend hands out short-lived signed URLs only to callers
it has already authorized (see health_report_service.get_report_detail /
media_service.list_media_for_report).
"""
from datetime import datetime

from pydantic import BaseModel

# Kept in sync with the `report-media` bucket's own file_size_limit /
# allowed_mime_types (see the migration) — enforced here too so a rejected
# upload gets a clear, immediate error instead of a raw storage-API failure.
ALLOWED_CONTENT_TYPES = {
    "image/jpeg": "IMAGE",
    "image/png": "IMAGE",
    "image/webp": "IMAGE",
    "video/mp4": "VIDEO",
    "video/quicktime": "VIDEO",
    "video/webm": "VIDEO",
}
MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB


class MediaOut(BaseModel):
    id: str
    media_type: str  # IMAGE | VIDEO — matches report_media_media_type_check
    url: str  # short-lived signed URL, not a stable/public link
    uploaded_at: datetime
