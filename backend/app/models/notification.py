"""
Pydantic schemas for `notifications` (Req #14 — in-app notifications as the
dependable delivery base for every role's "something changed" moments).

Every notification targets exactly one recipient and carries a plain-
language title/message plus a `type` that tells the frontend what kind of
thing happened. `related_report_id`/`related_alert_id` are optional — when
set, the frontend can link straight through to the underlying case or alert
(the same "link back to the real thing, don't duplicate it" pattern already
used by app/models/history.py's HistoryEvent).

FINAL REMAINING FIXES pass (issue #3): `title`/`message` alone are English
text baked in at write time — no key the frontend's existing i18n system
(react-i18next) can translate. `title_key`/`message_key` (an i18n key, e.g.
"notifications.messages.caseResolved.title") plus `params` (the values to
interpolate into that key's translated template — an actor's name, a
district, a status code; never someone's own free-text words) let the
frontend call the SAME t() function it already uses for every other string
in the app. Both are optional and nullable by design: `title`/`message`
remain the real, always-present fallback (used verbatim whenever a key is
absent, or isn't one of the frontend's known keys) — this row shape never
requires that a service call site to actually pass them, so any code that
still only calls notification_service.create()/create_for_many() with plain
text keeps behaving exactly as before.
"""
from datetime import datetime
from typing import Any, Dict, Optional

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
    # See this module's docstring. Absent (None) on every notification
    # created before this pass, and on any notification type this pass
    # deliberately leaves as plain text (see notification_service.py) --
    # the frontend falls back to title/message whenever these are None.
    title_key: Optional[str] = None
    message_key: Optional[str] = None
    params: Optional[Dict[str, Any]] = None


class UnreadCount(BaseModel):
    unread_count: int
