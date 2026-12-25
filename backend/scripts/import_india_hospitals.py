"""Import named hospital objects from OpenStreetMap into PulseRoute's SQLAlchemy DB.

Run from backend/:
    python scripts/import_india_hospitals.py --city Bagalkot
    python scripts/import_india_hospitals.py --city Bengaluru
    python scripts/import_india_hospitals.py                 # all configured cities

This is a public directory import, not a verified emergency-capacity feed.
"""
from __future__ import annotations
import argparse, json, re, sys, time, unicodedata
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from sqlalchemy import or_
from sqlalchemy.orm import Session

# Allow direct execution from backend/scripts without changing the user's environment.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / ".env")

from app.db.database import Base, SessionLocal, engine
from app import models  # noqa: F401 - register all SQLAlchemy models
from app.models.hospital import Hospital
from app.models.hospital_directory_metadata import HospitalDirectoryMetadata

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
USER_AGENT = "PulseRouteStudentPrototype/1.0 (OpenStreetMap public hospital directory importer)"
# city: latitude, longitude, query radius in metres. Coverage depends on OSM mapping.
CITIES = {
    "Bagalkot": (16.1691, 75.6615, 18000),
    "Bengaluru": (12.9716, 77.5946, 24000),
    "Hubballi-Dharwad": (15.3647, 75.1240, 20000),
    "Belagavi": (15.8497, 74.4977, 18000),
    "Mysuru": (12.2958, 76.6394, 18000),
    "Mangaluru": (12.9141, 74.8560, 16000),
    "Shivamogga": (13.9299, 75.5681, 15000),
    "Davangere": (14.4644, 75.9218, 15000),
    "Ballari": (15.1394, 76.9214, 15000),
    "Kalaburagi": (17.3297, 76.8343, 16000),
    "Vijayapura": (16.8302, 75.7100, 15000),
    "Tumakuru": (13.3409, 77.1010, 15000),
    "Udupi": (13.3409, 74.7421, 12000),
    "Hassan": (13.0068, 76.0996, 12000),
    "Chikkamagaluru": (13.3161, 75.7720, 12000),
    "Raichur": (16.2120, 77.3439, 12000),
    "Koppal": (15.3500, 76.1548, 10000),
    "Gadag": (15.4167, 75.6167, 10000),
    "Haveri": (14.7951, 75.3991, 10000),
    "Kolar": (13.1367, 78.1292, 10000),
    "Chennai": (13.0827, 80.2707, 25000),
    "Hyderabad": (17.3850, 78.4867, 25000),
    "Mumbai": (19.0760, 72.8777, 25000),
    "Pune": (18.5204, 73.8567, 22000),
    "Delhi": (28.6139, 77.2090, 25000),
    "Kolkata": (22.5726, 88.3639, 22000),
    "Ahmedabad": (23.0225, 72.5714, 22000),
    "Jaipur": (26.9124, 75.7873, 20000),
    "Lucknow": (26.8467, 80.9462, 20000),
    "Kochi": (9.9312, 76.2673, 18000),
    "Thiruvananthapuram": (8.5241, 76.9366, 18000),
    "Coimbatore": (11.0168, 76.9558, 18000),
    "Madurai": (9.9252, 78.1198, 16000),
    "Visakhapatnam": (17.6868, 83.2185, 18000),
    "Vijayawada": (16.5062, 80.6480, 15000),
    "Bhopal": (23.2599, 77.4126, 18000),
    "Indore": (22.7196, 75.8577, 18000),
    "Nagpur": (21.1458, 79.0882, 18000),
    "Patna": (25.5941, 85.1376, 18000),
    "Bhubaneswar": (20.2961, 85.8245, 15000),
    "Chandigarh": (30.7333, 76.7794, 14000),
    "Guwahati": (26.1445, 91.7362, 15000),
    "Dehradun": (30.3165, 78.0322, 14000),
    "Amritsar": (31.6340, 74.8723, 14000),
    "Varanasi": (25.3176, 82.9739, 14000),
    "Ranchi": (23.3441, 85.3096, 14000),
    "Raipur": (21.2514, 81.6296, 14000),
}


def norm(value: str | None) -> str:
    value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def query_overpass(city: str, lat: float, lon: float, radius: int) -> list[dict]:
    """Fetch hospital objects with smaller independent queries and resilient retries.

    Overpass public instances can return 429/502/503/504 during busy periods. Queries
    are split by tag to reduce server load; objects are merged by OSM type and ID.
    """
    queries = [
        f'''[out:json][timeout:45];(node[\"amenity\"=\"hospital\"](around:{radius},{lat},{lon});way[\"amenity\"=\"hospital\"](around:{radius},{lat},{lon});relation[\"amenity\"=\"hospital\"](around:{radius},{lat},{lon}););out center tags;''',
        f'''[out:json][timeout:45];(node[\"healthcare\"=\"hospital\"](around:{radius},{lat},{lon});way[\"healthcare\"=\"hospital\"](around:{radius},{lat},{lon});relation[\"healthcare\"=\"hospital\"](around:{radius},{lat},{lon}););out center tags;''',
    ]
    merged: dict[tuple[str, str], dict] = {}
    errors: list[str] = []
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        for query_index, query in enumerate(queries, start=1):
            succeeded = False
            for endpoint in OVERPASS_ENDPOINTS:
                for attempt in range(3):
                    try:
                        response = session.post(endpoint, data={"data": query}, timeout=(12, 90))
                        if response.status_code in (429, 502, 503, 504):
                            raise requests.HTTPError(f"HTTP {response.status_code} from {endpoint}", response=response)
                        response.raise_for_status()
                        payload = response.json()
                        for element in payload.get("elements", []):
                            key = (str(element.get("type", "unknown")), str(element.get("id", "")))
                            merged[key] = element
                        succeeded = True
                        break
                    except (requests.RequestException, ValueError) as exc:
                        errors.append(f"query {query_index}, {endpoint}, attempt {attempt + 1}: {exc}")
                        if attempt < 2:
                            time.sleep(2 ** attempt + 1)
                if succeeded:
                    break
                # Cool down briefly before trying a different public endpoint.
                time.sleep(1.5)
            if not succeeded:
                raise RuntimeError(
                    f"Overpass query {query_index}/2 failed on all configured endpoints. "
                    f"Last error: {errors[-1] if errors else 'unknown error'}"
                )
            # Be polite to public instances between the two independent queries.
            if query_index < len(queries):
                time.sleep(1.0)
    return list(merged.values())


def element_coords(el: dict) -> tuple[float, float] | None:
    lat = el.get("lat", (el.get("center") or {}).get("lat"))
    lon = el.get("lon", (el.get("center") or {}).get("lon"))
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def address_from_tags(tags: dict, city: str) -> str:
    parts = [tags.get(k) for k in ("addr:housenumber", "addr:street", "addr:suburb", "addr:city", "addr:district", "addr:state") if tags.get(k)]
    if not any(k.startswith("addr:") for k in tags):
        return city
    if city not in parts:
        parts.append(city)
    return ", ".join(dict.fromkeys(parts))[:255]


def match_existing(db: Session, name: str, lat: float, lon: float) -> Hospital | None:
    # Exact normalized-name matches within ~1.5 km, then coordinate-near match within ~120 m.
    all_near = db.query(Hospital).filter(
        Hospital.latitude.between(lat - 0.015, lat + 0.015),
        Hospital.longitude.between(lon - 0.015, lon + 0.015),
    ).all()
    n = norm(name)
    for h in all_near:
        if norm(h.hospital_name) == n:
            return h
    for h in all_near:
        # Approximate coordinate distance is adequate for duplicate detection only.
        dy, dx = (h.latitude - lat) * 111_000, (h.longitude - lon) * 111_000 * max(0.2, abs(__import__('math').cos(__import__('math').radians(lat))) )
        if (dy * dy + dx * dx) ** 0.5 < 120:
            return h
    return None


def import_city(db: Session, city: str) -> tuple[int, int, int]:
    lat, lon, radius = CITIES[city]
    elements = query_overpass(city, lat, lon, radius)
    inserted = matched = skipped = 0
    for el in elements:
        tags = el.get("tags") or {}
        name = (tags.get("name") or tags.get("official_name") or tags.get("short_name") or "").strip()
        coords = element_coords(el)
        if not name or not coords:
            skipped += 1
            continue
        hlat, hlon = coords
        hospital = match_existing(db, name, hlat, hlon)
        if hospital is None:
            hospital = Hospital(
                hospital_name=name[:150], address=address_from_tags(tags, city),
                latitude=hlat, longitude=hlon,
                emergency_available=False, accepts_emergencies=False,
                available_doctors_count=0, emergency_beds_available=0,
            )
            db.add(hospital)
            db.flush()
            inserted += 1
        else:
            matched += 1
            # Improve missing address/coordinate details without overwriting populated user data.
            if not hospital.address:
                hospital.address = address_from_tags(tags, city)
            if hospital.latitude == 0 or hospital.longitude == 0:
                hospital.latitude, hospital.longitude = hlat, hlon
        osm_type, osm_id = str(el.get("type", "unknown")), str(el.get("id", ""))
        meta = db.query(HospitalDirectoryMetadata).filter(
            or_(
                (HospitalDirectoryMetadata.osm_type == osm_type) & (HospitalDirectoryMetadata.osm_id == osm_id),
                HospitalDirectoryMetadata.hospital_id == hospital.id,
            )
        ).first()
        specialties = "; ".join(v for k, v in tags.items() if k.startswith("healthcare:speciality") and v)
        if not specialties:
            specialties = tags.get("healthcare:speciality") or tags.get("medical_system")
        if meta is None:
            meta = HospitalDirectoryMetadata(hospital_id=hospital.id, osm_type=osm_type, osm_id=osm_id)
            db.add(meta)
        meta.hospital_id = hospital.id
        meta.osm_type, meta.osm_id, meta.city = osm_type, osm_id, city
        meta.healthcare = tags.get("healthcare") or tags.get("amenity")
        meta.specialities = str(specialties)[:500] if specialties else None
        meta.tags_json = json.dumps(tags, ensure_ascii=False)
        meta.source = "OpenStreetMap"
        meta.imported_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return len(elements), inserted, matched


def main() -> int:
    parser = argparse.ArgumentParser(description="Import OpenStreetMap hospital listings into PulseRoute's configured database.")
    parser.add_argument("--city", help="Import one configured city (case-insensitive). Defaults to all configured cities.")
    parser.add_argument("--list-cities", action="store_true", help="List available city names and exit.")
    parser.add_argument("--pause", type=float, default=1.5, help="Seconds to wait between city queries (default: 1.5).")
    args = parser.parse_args()
    if args.list_cities:
        print("\n".join(CITIES))
        return 0
    if args.city:
        chosen = next((c for c in CITIES if c.casefold() == args.city.casefold()), None)
        if not chosen:
            print(f"Unknown city: {args.city}. Use --list-cities to see supported cities.", file=sys.stderr)
            return 2
        cities = [chosen]
    else:
        cities = list(CITIES)
    Base.metadata.create_all(bind=engine)
    failures = 0
    db = SessionLocal()
    try:
        for index, city in enumerate(cities):
            try:
                objects, inserted, matched = import_city(db, city)
                print(f"{city}: {objects} map objects; {inserted} inserted; {matched} matched existing")
            except Exception as exc:
                db.rollback()
                failures += 1
                print(f"{city}: FAILED ({type(exc).__name__}: {exc})")
            if index < len(cities) - 1:
                time.sleep(max(0, args.pause))
    finally:
        db.close()
    print(f"Import complete: {len(cities) - failures} succeeded, {failures} failed. Failed cities can be retried with --city CITY.")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
