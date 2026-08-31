"""
Pydantic schemas for `vaccination_records` and `treatment_records`.

MAJOR PHASE 1 (Health Records, Field Support, Diagnostics & Referral
Ecosystem): both tables already existed in the schema, unused until now —
these models mirror their columns exactly (see the migration history / Phase
0 notes), the same "match the real table" discipline used throughout this
backend (see app/models/animal.py's own comment on this).

Both tables share the same "exactly one of animal_id / herd_id" rule as
`health_reports` (see health_reports_check1 and this table's own
`*_check` constraint) — record vaccination/treatment either against one
specific animal or a whole herd, never neither, never both.
"""
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, model_validator


def _validate_exactly_one_association(animal_id: Optional[str], herd_id: Optional[str]) -> None:
    if bool(animal_id) == bool(herd_id):
        raise ValueError("Exactly one of animal_id or herd_id must be set.")


class VaccinationCreate(BaseModel):
    animal_id: Optional[str] = None
    herd_id: Optional[str] = None
    vaccine_name: str = Field(min_length=1, max_length=200)
    vaccination_date: date
    # Supports a future vaccination-reminder feature without building one
    # now (README/brief: "design should support future vaccination
    # reminders, but do not build a large reminder system in this phase").
    next_due_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _check_association(self) -> "VaccinationCreate":
        _validate_exactly_one_association(self.animal_id, self.herd_id)
        return self


class VaccinationOut(BaseModel):
    id: str
    animal_id: Optional[str] = None
    herd_id: Optional[str] = None
    vaccine_name: str
    vaccination_date: date
    next_due_date: Optional[date] = None
    administered_by: Optional[str] = None
    # Denormalized display name — resolved server-side (profile_service) so
    # the frontend never has to fetch a separate profile just to show who
    # administered a vaccination.
    administered_by_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None


class TreatmentCreate(BaseModel):
    animal_id: Optional[str] = None
    herd_id: Optional[str] = None
    # Optional link back to the health report/case this treatment addresses
    # — see treatment_records_related_report_id_fkey. Not required: routine
    # field treatment/first-aid may have no associated report at all.
    related_report_id: Optional[str] = None
    treatment_date: date
    treatment_description: str = Field(min_length=1, max_length=1000)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _check_association(self) -> "TreatmentCreate":
        _validate_exactly_one_association(self.animal_id, self.herd_id)
        return self


class TreatmentOut(BaseModel):
    id: str
    animal_id: Optional[str] = None
    herd_id: Optional[str] = None
    related_report_id: Optional[str] = None
    treatment_date: date
    treatment_description: str
    provided_by: Optional[str] = None
    provided_by_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
