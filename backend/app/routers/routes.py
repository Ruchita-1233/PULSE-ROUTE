
from fastapi import APIRouter, Depends, HTTPException
from app.core.dependencies import get_current_user
from app.models.user import User
from app.schemas.route import RouteRequest, RouteResponse
from app.services.routing import find_shortest_route

router = APIRouter(prefix="/routes", tags=["Routes"])


@router.post("/shortest", response_model=RouteResponse)
def calculate_shortest_route(
    data: RouteRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        result = find_shortest_route(data.start, data.destination)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))

    # Simulated average ambulance speed: 40 km/h
    estimated_time = (result["distance_km"] / 40) * 60

    return {
        "route": result["route"],
        "distance_km": result["distance_km"],
        "estimated_time_minutes": round(estimated_time, 2),
    }
