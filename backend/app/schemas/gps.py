
from pydantic import BaseModel, Field


class GPSLocationUpdate(BaseModel):
    ambulance_id: int = Field(gt=0)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class GPSLocationResponse(BaseModel):
    ambulance_id: int
    latitude: float
    longitude: float
    location_updated: bool
