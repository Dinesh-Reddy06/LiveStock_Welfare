"""
Pydantic schemas for `notifications` (Req #14 — in-app notifications as the
dependable delivery base for every role's "something changed" moments).

Every notification targets exactly one recipient and carries a plain-
language title/message plus a `type` that tells the frontend what kind of
thing happened. `related_report_id`/`related_alert_id` are optional — when
set, the frontend can link straight through to the underlying case or alert
(the same "link back to the real thing, don't duplicate it" pattern already
used by app/models/history.py's HistoryEvent).
"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel

NOTIFICATION_TYPES = ("CASE_UPDATE", "ALERT", "TRIAGE_RESULT", "VACCINATION_REMINDER", "GENERAL")


class NotificationOut(BaseModel):
    id: str
    type: str
    title: str
    message: str
    is_read: bool
    related_report_id: Optional[str] = None
    related_alert_id: Optional[str] = None
    created_at: datetime


class UnreadCount(BaseModel):
    unread_count: int
