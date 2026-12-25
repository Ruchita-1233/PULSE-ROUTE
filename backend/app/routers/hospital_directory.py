from __future__ import annotations
import json, math
from typing import Optional
import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.db.database import get_db
from app.models.hospital import Hospital
from app.models.hospital_directory_metadata import HospitalDirectoryMetadata

router = APIRouter(prefix="/api/directory", tags=["Hospital directory & recommendations"])


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p = math.pi / 180
    dlat, dlon = (lat2-lat1)*p, (lon2-lon1)*p
    a = math.sin(dlat/2)**2 + math.cos(lat1*p)*math.cos(lat2*p)*math.sin(dlon/2)**2
    return 2*r*math.asin(math.sqrt(max(0, min(1, a))))


def as_record(h: Hospital, meta: Optional[HospitalDirectoryMetadata], origin: tuple[float, float] | None = None):
    tags = {}
    if meta and meta.tags_json:
        try: tags = json.loads(meta.tags_json)
        except (TypeError, ValueError): pass
    specialities = meta.specialities if meta else None
    return {
        "id": h.id,
        "name": h.hospital_name,
        "address": h.address,
        "area": h.address or (meta.city if meta else "Address not listed"),
        "city": meta.city if meta else None,
        "lat": h.latitude,
        "lon": h.longitude,
        "capabilities": specialities or tags.get("healthcare") or tags.get("amenity") or "Hospital listing; services not specified",
        "healthcare": meta.healthcare if meta else None,
        "specialities": specialities,
        "source": meta.source if meta else "Existing PulseRoute record; source not recorded",
        "osm_type": meta.osm_type if meta else None,
        "osm_id": meta.osm_id if meta else None,
        "emergency_acceptance": "Unconfirmed",
        "availability": {"status": "NOT CONNECTED", "beds": None, "icu": None, "emergencyAcceptance": "Unconfirmed"},
        "straight_line_distance_km": round(distance_km(origin[0], origin[1], h.latitude, h.longitude), 2) if origin else None,
    }


@router.get("/hospitals")
def list_directory_hospitals(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(60, ge=1, le=250),
    limit: int = Query(100, ge=1, le=500),
    city: str | None = None,
    db: Session = Depends(get_db),
):
    """Public directory endpoint; no live capacity or emergency acceptance is implied."""
    q = db.query(Hospital, HospitalDirectoryMetadata).outerjoin(
        HospitalDirectoryMetadata, HospitalDirectoryMetadata.hospital_id == Hospital.id
    )
    if city:
        q = q.filter(HospitalDirectoryMetadata.city.ilike(f"%{city.strip()}%"))
    origin = (latitude, longitude)
    records = []
    for hospital, meta in q.all():
        d = distance_km(latitude, longitude, hospital.latitude, hospital.longitude)
        if d <= radius_km:
            records.append((d, as_record(hospital, meta, origin)))
    records.sort(key=lambda item: item[0])
    return {"count": min(len(records), limit), "total_in_radius": len(records), "radius_km": radius_km,
            "source": "PulseRoute database; OpenStreetMap records are identified by source metadata",
            "availability_note": "Live beds, ICU capacity, and emergency acceptance are not connected.",
            "hospitals": [record for _, record in records[:limit]]}


@router.get("/recommendations")
def recommend_hospitals(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(60, ge=1, le=250),
    limit: int = Query(3, ge=1, le=10),
    required_service: str | None = None,
    db: Session = Depends(get_db),
):
    """Rank listed hospitals by road ETA when OSRM responds, otherwise disclose fallback.

    A requested service is only considered a confirmed directory-tag match when OSM tags
    explicitly mention it. Missing tags are treated as unknown, not as capability absence.
    """
    q = db.query(Hospital, HospitalDirectoryMetadata).outerjoin(
        HospitalDirectoryMetadata, HospitalDirectoryMetadata.hospital_id == Hospital.id
    )
    candidates = []
    for h, meta in q.all():
        d = distance_km(latitude, longitude, h.latitude, h.longitude)
        if d <= radius_km:
            rec = as_record(h, meta, (latitude, longitude))
            rec["distance_km"] = round(d, 2)
            rec["route_distance_km"] = None
            rec["eta_minutes"] = None
            rec["route_source"] = "not calculated"
            rec["service_match"] = "unknown"
            if required_service:
                searchable = " ".join([rec.get("specialities") or "", rec.get("capabilities") or "", (meta.tags_json if meta else "")]).casefold()
                if required_service.casefold() in searchable:
                    rec["service_match"] = "directory tag match (not clinically verified)"
                else:
                    rec["service_match"] = "not confirmed by directory tags"
            candidates.append(rec)
    candidates.sort(key=lambda h: h["distance_km"])
    candidates = candidates[:20]
    if not candidates:
        return {"count": 0, "recommendations": [], "ranking_basis": "No database-listed hospitals within radius.",
                "availability_note": "No live capacity or acceptance integration is available."}

    # One OSRM table request compares multiple destination candidates efficiently.
    coordinates = [f"{longitude},{latitude}"] + [f"{h['lon']},{h['lat']}" for h in candidates]
    route_source = "OSRM road-route estimate"
    try:
        url = "https://router.project-osrm.org/table/v1/driving/" + ";".join(coordinates)
        response = requests.get(url, params={"sources": "0", "destinations": ";".join(str(i) for i in range(1, len(coordinates))), "annotations": "distance,duration"}, timeout=(5, 20))
        response.raise_for_status()
        data = response.json()
        if data.get("code") != "Ok": raise ValueError("OSRM returned no route table")
        durations = (data.get("durations") or [[]])[0]
        distances = (data.get("distances") or [[]])[0]
        for i, h in enumerate(candidates):
            if i < len(durations) and durations[i] is not None:
                h["eta_minutes"] = round(float(durations[i]) / 60, 1)
                h["route_distance_km"] = round(float(distances[i]) / 1000, 2) if i < len(distances) and distances[i] is not None else None
                h["route_source"] = route_source
    except (requests.RequestException, ValueError, TypeError, IndexError):
        route_source = "straight-line fallback; OSRM unavailable"
        for h in candidates:
            h["route_source"] = route_source

    def rank(h):
        # Explicit directory-tag matches rank first when requested; absent tags remain unknown, not proof of no capability.
        service_penalty = 0 if not required_service or h["service_match"].startswith("directory tag match") else 1
        return (service_penalty, h["eta_minutes"] is None, h["eta_minutes"] if h["eta_minutes"] is not None else h["distance_km"], h["distance_km"])
    candidates.sort(key=rank)
    result = candidates[:limit]
    for index, h in enumerate(result, 1):
        h["rank"] = index
        h["recommendation_reason"] = (
            f"Ranked by {h['route_source']} and proximity. "
            + (f"Service tag: {h['service_match']}. " if required_service else "")
            + "Emergency intake, bed count, ICU capacity, and clinical suitability are unconfirmed."
        )
    return {"count": len(result), "recommendations": result,
            "ranking_basis": "Road ETA from OSRM when available, then proximity; this is not a clinical decision.",
            "required_service": required_service,
            "availability_note": "Live beds, ICU capacity and acceptance are NOT CONNECTED. Confirm with the hospital before any real-world use."}
