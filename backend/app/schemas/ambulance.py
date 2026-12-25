
from pydantic import BaseModel, Field, ConfigDict


class AmbulanceCreate(BaseModel):
    ambulance_number: str = Field(min_length=2, max_length=50)
    driver_name: str | None = Field(default=None, max_length=100)
    status: str = "AVAILABLE"


class AmbulanceResponse(BaseModel):
    id: int
    ambulance_number: str
    driver_name: str | None
    status: str
    is_active: bool
    operator_id: int | None

    model_config = ConfigDict(from_attributes=True)


class AmbulanceStatusUpdate(BaseModel):
    status: str
