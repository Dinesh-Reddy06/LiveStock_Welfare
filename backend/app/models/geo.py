"""
Response/request models for Phase 6: Smart Geographic Routing & Jurisdiction
Management. District-based only -- see app/services/geo_service.py for why
(coordinates on `locations` are currently unpopulated).

PHASE 1 (2026): `DistrictAssignment` backed the old, editable
GET/PUT /vet/service-areas, /para-vet/service-areas and
/official/jurisdictions endpoints. Those endpoints were removed under the
new "prototype location rule" (a vet/para-vet's primary district + service
areas, and an official's single jurisdiction district, are captured once at
registration and are display-only afterward -- see ProfileCreate and
Profile.primary_district/service_areas in app/models/profile.py). This model
is kept only in case a future phase needs a read-only echo of the same
shape; nothing currently constructs it.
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
