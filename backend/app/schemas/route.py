
from pydantic import BaseModel, Field


class RouteRequest(BaseModel):
    start: str = Field(min_length=1)
    destination: str = Field(min_length=1)


class RouteResponse(BaseModel):
    route: list[str]
    distance_km: float
    estimated_time_minutes: float
