"""Unified animal/herd health-history timeline (MAJOR PHASE 1, section B).

Deliberately a thin, read-only PRESENTATION model — it does not duplicate
any record. Each `HistoryEvent` just points back at the real row (health
report, vaccination, treatment, or diagnostic referral) that already exists
in its own table; see app/services/history_service.py for how it's
assembled. A veterinarian or para-vet reviewing an animal/herd gets one
chronological view instead of four separate queries; a farmer sees the same
timeline for their own animals/herds."""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel

from app.models.animal import AnimalOut
from app.models.herd import HerdOut

HISTORY_EVENT_TYPES = ("HEALTH_REPORT", "VACCINATION", "TREATMENT", "DIAGNOSTIC_REFERRAL")


class HistoryEvent(BaseModel):
    id: str
    event_type: str
    occurred_at: datetime
    title: str
    description: Optional[str] = None
    # A free-form status label meaningful for that event_type (report
    # status, referral status) — None for event types with no status concept
    # (e.g. a vaccination).
    status: Optional[str] = None
    recorded_by_name: Optional[str] = None
    # Present on HEALTH_REPORT and DIAGNOSTIC_REFERRAL events so the
    # frontend can link straight to the underlying case.
    related_report_id: Optional[str] = None


class AnimalHistory(BaseModel):
    animal: AnimalOut
    events: List[HistoryEvent]


class HerdHistory(BaseModel):
    herd: HerdOut
    events: List[HistoryEvent]
