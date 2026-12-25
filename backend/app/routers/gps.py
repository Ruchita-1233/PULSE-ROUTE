
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderServiceError, GeocoderTimedOut

from app.core.dependencies import get_current_user
from app.db.database import get_db
from app.models.ambulance import Ambulance
from app.models.gps_location import GPSLocation
from app.models.user import User
from app.schemas.gps import GPSLocationUpdate, GPSLocationResponse
from app.schemas.gps_address import GPSAddressUpdate, GPSAddressResponse


router = APIRouter(prefix="/gps", tags=["GPS"])


def get_geolocator():
    return Nominatim(
        user_agent="smart_ambulance_traffic_management"
    )


# 1. Search for an address and return multiple matching places.
# This endpoint does not save coordinates.
@router.get("/search-address")
def search_address(
    q: str,
    current_user: User = Depends(get_current_user),
):
    query = q.strip()

    if len(query) < 3:
        raise HTTPException(
            status_code=422,
            detail="Enter at least 3 characters.",
        )

    try:
        results = get_geolocator().geocode(
            query,
            exactly_one=False,
            limit=5,
            addressdetails=True,
            timeout=10,
        )
    except (GeocoderTimedOut, GeocoderServiceError):
        raise HTTPException(
            status_code=503,
            detail="Address search is temporarily unavailable. Please try again.",
        )

    if not results:
        return {"results": []}

    return {
        "results": [
            {
                "address": place.address,
                "latitude": place.latitude,
                "longitude": place.longitude,
            }
            for place in results
        ]
    }


# 2. Save the coordinates of a user-selected address.

@router.post(
    "/update-by-address",
    response_model=GPSAddressResponse,
)
def update_gps_by_address(
    data: GPSAddressUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ambulance = db.query(Ambulance).filter(
        Ambulance.id == data.ambulance_id
    ).first()

    if ambulance is None:
        raise HTTPException(
            status_code=404,
            detail="Ambulance not found.",
        )

    location = db.query(GPSLocation).filter(
        GPSLocation.ambulance_id == data.ambulance_id
    ).first()

    if location:
        location.latitude = data.latitude
        location.longitude = data.longitude
    else:
        location = GPSLocation(
            ambulance_id=data.ambulance_id,
            latitude=data.latitude,
            longitude=data.longitude,
        )
        db.add(location)

    try:
        db.commit()
        db.refresh(location)
    except Exception:
        db.rollback()
        raise

    return {
        "ambulance_id": location.ambulance_id,
        "address": data.address,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "location_updated": True,
    }


# 3. Existing endpoint: update GPS using coordinates.
@router.post("/update", response_model=GPSLocationResponse)
def update_gps_location(
    data: GPSLocationUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not -90 <= data.latitude <= 90:
        raise HTTPException(
            status_code=422,
            detail="Latitude must be between -90 and 90.",
        )

    if not -180 <= data.longitude <= 180:
        raise HTTPException(
            status_code=422,
            detail="Longitude must be between -180 and 180.",
        )

    ambulance = db.query(Ambulance).filter(
        Ambulance.id == data.ambulance_id
    ).first()

    if ambulance is None:
        raise HTTPException(
            status_code=404,
            detail="Ambulance not found.",
        )

    location = db.query(GPSLocation).filter(
        GPSLocation.ambulance_id == data.ambulance_id
    ).first()

    if location:
        location.latitude = data.latitude
        location.longitude = data.longitude
    else:
        location = GPSLocation(
            ambulance_id=data.ambulance_id,
            latitude=data.latitude,
            longitude=data.longitude,
        )
        db.add(location)

    try:
        db.commit()
        db.refresh(location)
    except Exception:
        db.rollback()
        raise

    return {
        "ambulance_id": location.ambulance_id,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "location_updated": True,
    }


# 4. Existing endpoint: retrieve saved GPS coordinates.
# Keep this dynamic route after the fixed routes above.
@router.get(
    "/{ambulance_id}",
    response_model=GPSLocationResponse,
)
def get_gps_location(
    ambulance_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    location = db.query(GPSLocation).filter(
        GPSLocation.ambulance_id == ambulance_id
    ).first()

    if location is None:
        raise HTTPException(
            status_code=404,
            detail="GPS location not found for this ambulance.",
        )

    return {
        "ambulance_id": location.ambulance_id,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "location_updated": True,
    }
