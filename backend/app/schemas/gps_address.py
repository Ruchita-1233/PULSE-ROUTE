
from pydantic import BaseModel, Field


class GPSAddressUpdate(BaseModel):
    ambulance_id: int = Field(gt=0)
    address: str = Field(min_length=3, max_length=500)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class GPSAddressResponse(BaseModel):
    ambulance_id: int
    address: str
    latitude: float
    longitude: float
    location_updated: bool
