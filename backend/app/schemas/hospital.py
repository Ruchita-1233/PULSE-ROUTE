from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


class HospitalCreate(BaseModel):
    hospital_name: str = Field(min_length=2, max_length=150)
    address: str | None = Field(default=None, max_length=255)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    emergency_available: bool = True


class HospitalAvailabilityUpdate(BaseModel):
    accepts_emergencies: bool
    available_doctors_count: int = Field(ge=0, le=10000)
    emergency_beds_available: int = Field(ge=0, le=100000)


class HospitalResponse(BaseModel):
    id: int
    hospital_name: str
    address: str | None
    latitude: float
    longitude: float
    emergency_available: bool
    accepts_emergencies: bool = False
    available_doctors_count: int = 0
    emergency_beds_available: int = 0
    status_updated_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class HospitalStaffLinkRequest(BaseModel):
    email: str = Field(min_length=5, max_length=150)
    hospital_id: int = Field(gt=0)
