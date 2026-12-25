
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.hospital import Hospital
from app.models.user import User
from app.schemas.hospital import HospitalCreate, HospitalResponse, HospitalAvailabilityUpdate, HospitalStaffLinkRequest
from app.core.dependencies import get_current_user


router = APIRouter(
    prefix="/hospitals",
    tags=["Hospitals"],
)


@router.post(
    "/",
    response_model=HospitalResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_hospital(
    data: HospitalCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hospital = Hospital(
        hospital_name=data.hospital_name,
        address=data.address,
        latitude=data.latitude,
        longitude=data.longitude,
        emergency_available=data.emergency_available,
    )

    db.add(hospital)
    db.commit()
    db.refresh(hospital)

    return hospital


@router.get("/", response_model=list[HospitalResponse])
def list_hospitals(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Hospital).order_by(Hospital.id).all()




def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Approximate straight-line distance between two coordinates (Haversine)."""
    import math
    earth_radius_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return earth_radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))


@router.get("/nearest")
def find_nearest_hospital(
    latitude: float,
    longitude: float,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Recommend the nearest hospital marked available for emergencies.

    Distance is straight-line distance for fast triage; it is not road distance
    or a guarantee of clinical capability. The frontend can then request a road route.
    """
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise HTTPException(status_code=422, detail="Valid latitude and longitude are required.")

    now = datetime.now(timezone.utc)
    hospitals = []
    for hospital in db.query(Hospital).all():
        stamp = hospital.status_updated_at
        if stamp is not None and stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        fresh = stamp is not None and now - stamp <= timedelta(minutes=30)
        if (hospital.emergency_available and hospital.accepts_emergencies
                and hospital.available_doctors_count > 0
                and hospital.emergency_beds_available > 0 and fresh):
            hospitals.append(hospital)
    if not hospitals:
        raise HTTPException(status_code=503, detail="No hospital has a fresh report confirming emergency intake, an available doctor and an emergency bed. Call 112 if this is an emergency.")

    nearest = min(hospitals, key=lambda h: _distance_km(latitude, longitude, h.latitude, h.longitude))
    return {
        "hospital": {
            "id": nearest.id,
            "hospital_name": nearest.hospital_name,
            "address": nearest.address,
            "latitude": nearest.latitude,
            "longitude": nearest.longitude,
            "emergency_available": nearest.emergency_available,
            "accepts_emergencies": nearest.accepts_emergencies,
            "available_doctors_count": nearest.available_doctors_count,
            "emergency_beds_available": nearest.emergency_beds_available,
            "status_updated_at": nearest.status_updated_at.isoformat() if nearest.status_updated_at else None,
        },
        "straight_line_distance_km": round(_distance_km(latitude, longitude, nearest.latitude, nearest.longitude), 2),
        "origin": {"latitude": latitude, "longitude": longitude},
        "selection_basis": "nearest hospital with fresh reported emergency intake, doctors and beds by straight-line distance",
        "important_note": "This status is hospital-reported and may change. Confirm by phone before arrival; calculate a road route before dispatch.",
    }




@router.put("/{hospital_id}/staff/{user_id}")
def link_hospital_staff(
    hospital_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Administrator links a verified hospital staff account to one hospital."""
    if (current_user.role or "").upper() != "ADMIN":
        raise HTTPException(status_code=403, detail="Only an administrator can link hospital staff accounts.")
    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    staff = db.query(User).filter(User.id == user_id).first()
    if not hospital or not staff:
        raise HTTPException(status_code=404, detail="Hospital or user account not found.")
    if (staff.role or "").upper() != "HOSPITAL_STAFF":
        raise HTTPException(status_code=422, detail="The user account must have the HOSPITAL_STAFF role.")
    staff.hospital_id = hospital_id
    db.commit()
    return {"message": "Hospital staff account linked.", "hospital_id": hospital_id, "user_id": user_id}




@router.post("/staff/link")
def link_hospital_staff(
    data: HospitalStaffLinkRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Admin-only helper to associate an already registered staff user with a hospital."""
    if (current_user.role or "").upper() not in {"ADMIN", "HOSPITAL_ADMIN"}:
        raise HTTPException(status_code=403, detail="Only an administrator can link hospital staff.")
    hospital = db.query(Hospital).filter(Hospital.id == data.hospital_id).first()
    staff = db.query(User).filter(User.email == data.email).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found.")
    if not staff:
        raise HTTPException(status_code=404, detail="No registered user found for that email.")
    staff.hospital_id = hospital.id
    staff.role = "HOSPITAL_STAFF"
    db.commit()
    return {"message": "Hospital staff linked successfully.", "user_email": staff.email, "hospital_id": hospital.id, "hospital_name": hospital.hospital_name, "role": staff.role}


@router.put("/{hospital_id}/availability")
def update_hospital_live_availability(
    hospital_id: int,
    data: HospitalAvailabilityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Hospital staff publish current emergency intake, doctor and bed counts.

    A hospital staff account must be linked to its hospital by an administrator.
    Administrators may update any hospital.
    """
    role = (current_user.role or "").upper()
    hospital = db.query(Hospital).filter(Hospital.id == hospital_id).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not found.")
    if role not in {"ADMIN", "HOSPITAL_ADMIN"}:
        if role != "HOSPITAL_STAFF" or current_user.hospital_id != hospital_id:
            raise HTTPException(status_code=403, detail="Only linked hospital staff or an administrator can update this hospital's live status.")
    hospital.accepts_emergencies = data.accepts_emergencies
    hospital.available_doctors_count = data.available_doctors_count
    hospital.emergency_beds_available = data.emergency_beds_available
    hospital.emergency_available = bool(data.accepts_emergencies and data.available_doctors_count > 0 and data.emergency_beds_available > 0)
    hospital.status_updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(hospital)
    return {
        "message": "Hospital emergency status updated.",
        "hospital_id": hospital.id,
        "accepts_emergencies": hospital.accepts_emergencies,
        "available_doctors_count": hospital.available_doctors_count,
        "emergency_beds_available": hospital.emergency_beds_available,
        "emergency_available": hospital.emergency_available,
        "status_updated_at": hospital.status_updated_at,
    }


@router.get("/{hospital_id}", response_model=HospitalResponse)
def get_hospital(
    hospital_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    hospital = db.query(Hospital).filter(
        Hospital.id == hospital_id
    ).first()

    if not hospital:
        raise HTTPException(
            status_code=404,
            detail="Hospital not found",
        )

    return hospital
