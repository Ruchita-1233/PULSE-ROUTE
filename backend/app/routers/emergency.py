"""Emergency recommendations using hospital-published live capacity and recorded ambulance GPS."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from math import radians, sin, cos, asin, sqrt
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.hospital import Hospital
from app.models.ambulance import Ambulance
from app.models.gps_location import GPSLocation
from app.services.routing import find_real_world_route

router = APIRouter(prefix="/emergency", tags=["Emergency Auto-Recommendation"])
STATUS_MAX_AGE_MINUTES = 30


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0088
    p1, p2 = radians(float(lat1)), radians(float(lat2))
    dp = radians(float(lat2) - float(lat1))
    dl = radians(float(lon2) - float(lon1))
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return r * 2 * asin(sqrt(min(1, a)))


def _fresh_status(hospital, now):
    stamp = hospital.status_updated_at
    if stamp is None:
        return False
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return now - stamp <= timedelta(minutes=STATUS_MAX_AGE_MINUTES)


def _eligible_hospitals(db):
    now = datetime.now(timezone.utc)
    records = db.query(Hospital).all()
    eligible = []
    for h in records:
        if not (h.emergency_available and h.accepts_emergencies):
            continue
        if int(h.available_doctors_count or 0) < 1 or int(h.emergency_beds_available or 0) < 1:
            continue
        if not _fresh_status(h, now):
            continue
        eligible.append({
            "id": h.id,
            "hospital_name": h.hospital_name,
            "address": h.address,
            "latitude": float(h.latitude),
            "longitude": float(h.longitude),
            "emergency_available": True,
            "accepts_emergencies": True,
            "available_doctors_count": int(h.available_doctors_count),
            "emergency_beds_available": int(h.emergency_beds_available),
            "status_updated_at": h.status_updated_at.isoformat() if h.status_updated_at else None,
            "availability_verified": True,
            "availability_source": "hospital_published_status",
        })
    return eligible


def _rank_by_road_route(origin_lat, origin_lon, candidates, limit=8):
    close = sorted(
        candidates,
        key=lambda h: haversine_km(origin_lat, origin_lon, h["latitude"], h["longitude"])
    )[:limit]
    ranked = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(find_real_world_route, origin_lat, origin_lon, h["latitude"], h["longitude"]): h
            for h in close
        }
        for future in as_completed(futures):
            h = futures[future]
            try:
                route = future.result()
                ranked.append((float(route["distance_km"]), h, route))
            except Exception:
                continue
    ranked.sort(key=lambda item: item[0])
    return ranked


@router.post("/auto-recommend")
def auto_recommend(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Recommend only hospitals that recently reported doctors, beds and emergency intake."""
    candidates = _eligible_hospitals(db)
    if not candidates:
        raise HTTPException(
            status_code=503,
            detail=(
                "No hospital has recently confirmed emergency intake, at least one available doctor, "
                "and an available emergency bed. The app will not guess hospital capacity. "
                "Call 112 in India for immediate emergency assistance."
            ),
        )

    patient_ranked = _rank_by_road_route(latitude, longitude, candidates)
    if not patient_ranked:
        raise HTTPException(status_code=503, detail="Road routing is temporarily unavailable. Call 112 if this is an emergency.")
    patient_distance, patient_hospital, patient_route = patient_ranked[0]

    available = db.query(Ambulance).filter(
        Ambulance.is_active.is_(True),
        Ambulance.status.in_(["AVAILABLE", "IDLE", "READY"]),
    ).all()
    ambulance_options = []
    for a in available:
        gps = db.query(GPSLocation).filter(GPSLocation.ambulance_id == a.id).first()
        if gps:
            ambulance_options.append((haversine_km(latitude, longitude, gps.latitude, gps.longitude), a, gps))
    ambulance_options.sort(key=lambda row: row[0])
    selected_ambulance = ambulance_options[0] if ambulance_options else None

    driver_hospital = None
    driver_route = None
    driver_distance = None
    if selected_ambulance:
        driver_ranked = _rank_by_road_route(
            float(selected_ambulance[2].latitude),
            float(selected_ambulance[2].longitude),
            candidates,
        )
        if driver_ranked:
            driver_distance, driver_hospital, driver_route = driver_ranked[0]

    return {
        "incident_location": {"latitude": latitude, "longitude": longitude},
        "hospital": patient_hospital,
        "straight_line_distance_km": round(haversine_km(latitude, longitude, patient_hospital["latitude"], patient_hospital["longitude"]), 2),
        "road_distance_km": round(patient_distance, 2),
        "duration_minutes": patient_route["duration_minutes"],
        "incident_to_hospital_route": patient_route,
        "driver_hospital_recommendation": driver_hospital,
        "ambulance_to_hospital_route": driver_route,
        "ambulance_to_hospital_road_distance_km": round(driver_distance, 2) if driver_distance is not None else None,
        "routes_compared": len(patient_ranked),
        "route_selection": "Shortest road distance among hospitals with a fresh, hospital-published doctor, bed and emergency-intake status",
        "ambulance_recommendation": ({
            "id": selected_ambulance[1].id,
            "ambulance_number": selected_ambulance[1].ambulance_number,
            "status": selected_ambulance[1].status,
            "distance_to_incident_km": round(selected_ambulance[0], 2),
            "gps": {"latitude": selected_ambulance[2].latitude, "longitude": selected_ambulance[2].longitude},
            "gps_updated_at": selected_ambulance[2].updated_at.isoformat() if selected_ambulance[2].updated_at else None,
        } if selected_ambulance else None),
        "capacity_status_max_age_minutes": STATUS_MAX_AGE_MINUTES,
        "operational_warning": "Availability reflects the hospital's latest reported status and may change. This prototype does not dispatch a real ambulance or contact a hospital.",
    }
