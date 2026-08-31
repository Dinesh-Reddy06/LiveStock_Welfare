"""
Response/request models for Phase 6: Smart Geographic Routing & Jurisdiction
Management. District-based only -- see app/services/geo_service.py for why
(coordinates on `locations` are currently unpopulated).

Both a veterinarian's service areas and an official's jurisdiction are the
same underlying shape (a set of district names), so they share one model
rather than two near-identical ones.
"""
from typing import List

from pydantic import BaseModel, Field


class DistrictAssignment(BaseModel):
    """GET/PUT body for /vet/service-areas and /official/jurisdictions.

    An empty list is a valid, meaningful state -- it means "unscoped": see
    the fallback rules in vet_case_service.list_cases and the
    official_service functions, which treat zero assigned districts as "no
    restriction" so an unconfigured account is never locked out.
    """

    districts: List[str] = Field(default_factory=list)
