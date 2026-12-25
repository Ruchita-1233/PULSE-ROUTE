
from pydantic import BaseModel, Field


class MovementRequest(BaseModel):
    ambulance_id: int = Field(gt=0)
    destination: str = "HOSPITAL"


class MovementResponse(BaseModel):
    ambulance_id: int
    current_node: str
    next_node: str | None
    route: list[str]
    distance_km: float
    remaining_distance_km: float
    estimated_time_minutes: float
    movement_status: str
