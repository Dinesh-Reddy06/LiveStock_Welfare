"""
In-app notifications (Req #14) — the dependable, always-on delivery base
that every workflow uses to tell one specific person "something changed."

Design:
  - Every notification targets exactly one profile (`user_id`). There is no
    broadcast-to-everyone primitive here — a workflow that needs to reach
    several people (e.g. "every vet currently covering this district")
    resolves that list explicitly first (see app/services/geo_service.py's
    `recipients_covering_district`/`officials_covering_district`, which
    reuse the exact same "unscoped or uncovered district" fallback rules
    vet_case_service/official_service already use for routing) and calls
    `create_for_many` with it.
  - Creation is meant to be best-effort and non-blocking, the same pattern
    already used for surveillance detection right after a report is saved
    (see health_report_service.submit_health_report) — every call site wraps
    create()/create_for_many() in its own try/except so a notification-write
    failure can never break the workflow that triggered it.
  - Email/SMS delivery is explicitly out of scope here (Req #14: "external
    delivery is separate from in-app notification creation") — this module
    only ever writes to/reads from the `notifications` table.
"""
from typing import Any, Dict, Iterable, List, Optional

from app.core.supabase_client import get_supabase_admin
from app.models.notification import NOTIFICATION_TYPES, NotificationOut


class NotificationError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def create(
    user_id: str,
    notif_type: str,
    title: str,
    message: str,
    related_report_id: Optional[str] = None,
    related_alert_id: Optional[str] = None,
    # FINAL REMAINING FIXES pass (issue #3): optional i18n key + params
    # (see app/models/notification.py's docstring for the full rationale).
    # `title`/`message` stay required plain English -- the honest fallback
    # for a caller that passes only a key the frontend doesn't recognize,
    # and for every call site that doesn't pass these at all.
    title_key: Optional[str] = None,
    message_key: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
) -> None:
    """Create one notification for one recipient. Callers are expected to
    wrap this in their own try/except (see this module's docstring) — it
    does not swallow errors itself, so a caller that cares can still notice
    and log a failure."""
    row = {
        "user_id": user_id,
        "type": notif_type if notif_type in NOTIFICATION_TYPES else "GENERAL",
        "title": title,
        "message": message,
        "related_report_id": related_report_id,
        "related_alert_id": related_alert_id,
        "title_key": title_key,
        "message_key": message_key,
        "params": params,
    }
    get_supabase_admin().table("notifications").insert(row).execute()


def create_for_many(
    user_ids: Iterable[str],
    notif_type: str,
    title: str,
    message: str,
    related_report_id: Optional[str] = None,
    related_alert_id: Optional[str] = None,
    title_key: Optional[str] = None,
    message_key: Optional[str] = None,
    params: Optional[Dict[str, Any]] = None,
) -> None:
    """Same as `create`, fanned out to several already-resolved recipients
    (deduplicated) — e.g. every vet covering the district a new case came
    from. One notification row per recipient; there is no shared/broadcast
    row, so each recipient's read state is independent."""
    for uid in sorted(set(uid for uid in user_ids if uid)):
        create(uid, notif_type, title, message, related_report_id, related_alert_id, title_key, message_key, params)


def list_for_user(user_id: str, limit: int = 50) -> List[NotificationOut]:
    rows = (
        get_supabase_admin()
        .table("notifications")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )
    return [NotificationOut(**row) for row in rows]


def unread_count(user_id: str) -> int:
    result = (
        get_supabase_admin()
        .table("notifications")
        .select("id", count="exact")
        .eq("user_id", user_id)
        .eq("is_read", False)
        .execute()
    )
    return result.count or 0


def mark_read(user_id: str, notification_id: str) -> NotificationOut:
    supabase = get_supabase_admin()
    existing = supabase.table("notifications").select("*").eq("id", notification_id).maybe_single().execute()
    # Same "don't leak existence" pattern used throughout this backend — a
    # notification belonging to someone else looks identical to one that
    # doesn't exist at all.
    if not existing or not existing.data or existing.data["user_id"] != user_id:
        raise NotificationError(404, "Notification not found.")
    result = supabase.table("notifications").update({"is_read": True}).eq("id", notification_id).execute()
    if not result.data:
        raise NotificationError(500, "Failed to update notification.")
    return NotificationOut(**result.data[0])


def mark_all_read(user_id: str) -> int:
    result = (
        get_supabase_admin()
        .table("notifications")
        .update({"is_read": True})
        .eq("user_id", user_id)
        .eq("is_read", False)
        .execute()
    )
    return len(result.data or [])
