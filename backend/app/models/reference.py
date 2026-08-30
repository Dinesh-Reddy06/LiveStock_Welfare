from typing import Optional

from pydantic import BaseModel


class SymptomOut(BaseModel):
    id: str
    code: str
    category: Optional[str] = None
    severity_weight: int


class LocationOut(BaseModel):
    id: str
    village: str
    block: Optional[str] = None
    district: str
    state: str
