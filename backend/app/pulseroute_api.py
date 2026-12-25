from __future__ import annotations
import json, os
import psycopg
from psycopg.rows import dict_row
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db.database import DATABASE_URL

router = APIRouter(prefix="/api", tags=["PulseRoute operations"])
# All PulseRoute operational events and hospital alerts share the PostgreSQL database.
POSTGRES_DSN = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# Gemini model configured in backend/.env. Older model names that are no longer
# available to new users are transparently upgraded to the currently recommended model.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
if GEMINI_MODEL in {"gemini-2.5-flash", "models/gemini-2.5-flash"}:
    GEMINI_MODEL = "gemini-3.8-flash"

def connect():
    return psycopg.connect(POSTGRES_DSN, row_factory=dict_row)

@contextmanager
def db_session():
    db = connect()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def init_db():
    with db_session() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY, type TEXT NOT NULL, detail TEXT NOT NULL,
            time TEXT NOT NULL, journey_id TEXT, payload TEXT NOT NULL DEFAULT '{}'
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS ix_events_time ON events(time DESC)")
        db.execute("""CREATE TABLE IF NOT EXISTS hospital_alerts (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL,
            hospital_name TEXT NOT NULL, patient_name TEXT NOT NULL,
            payload TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS ix_hospital_alerts_created ON hospital_alerts(created_at DESC)")

init_db()

class EventIn(BaseModel):
    id: str
    type: str = Field(min_length=1, max_length=100)
    detail: str = Field(default="", max_length=2000)
    time: str | None = None
    journeyId: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


# Bagalkot city-wide OpenStreetMap junction inventory and software pre-alert receiver.
# The receiver stores alerts in PulseRoute's event database; it does not control a physical signal.
BAGALKOT_BBOX = (16.08, 75.58, 16.28, 75.82)  # south, west, north, east
# Tender-listed candidate locations supplied for the Bagalkot project demo.
# They are intentionally NOT assigned guessed coordinates or labelled operational.
BAGALKOT_TENDER_CANDIDATES = [
    "Kalidas Circle", "Gaddanakeri Cross", "Navanagar Bus Stand Circle",
    "Bagalkot Bus Stand Circle", "LIC Circle", "Basaveshwara Circle",
    "APMC Circle", "Engineering College Circle",
]
_BAGALKOT_JUNCTION_CACHE: dict[str, Any] = {"fetched_at": None, "items": []}

class JunctionPreAlertIn(BaseModel):
    journey_id: str = Field(min_length=1, max_length=100)
    ambulance_id: str = Field(min_length=1, max_length=100)
    junction_id: str = Field(min_length=1, max_length=120)
    junction_name: str = Field(min_length=1, max_length=200)
    junction_type: str = Field(min_length=1, max_length=60)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    ambulance_latitude: float = Field(ge=-90, le=90)
    ambulance_longitude: float = Field(ge=-180, le=180)
    distance_m: float = Field(ge=0, le=100000)
    eta_seconds: float = Field(ge=0, le=86400)
    source: str = "OpenStreetMap"
    gps_mode: str = Field(default="route_emulator", pattern="^(route_emulator|device_gps)$")


def _load_bagalkot_osm_junctions(force: bool = False) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    cached_at = _BAGALKOT_JUNCTION_CACHE.get("fetched_at")
    if not force and cached_at and _BAGALKOT_JUNCTION_CACHE.get("items") and (now - cached_at).total_seconds() < 900:
        return _BAGALKOT_JUNCTION_CACHE["items"]
    south, west, north, east = BAGALKOT_BBOX
    query = (
        '[out:json][timeout:55];'
        f'way["highway"~"^(primary|secondary|tertiary|unclassified|residential|living_street|service)$"]({south},{west},{north},{east});'
        'out body;>;out skel qt;'
        f'node["highway"~"^(traffic_signals|stop|mini_roundabout)$"]({south},{west},{north},{east});out body;'
    )
    endpoints = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
    payload = None
    last_error = None
    for endpoint in endpoints:
        try:
            response = requests.post(endpoint, data={"data": query}, headers={"User-Agent": "PulseRouteStudentProject/1.0"}, timeout=(8, 65))
            response.raise_for_status()
            payload = response.json()
            break
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
    if payload is None:
        raise HTTPException(status_code=502, detail=f"OpenStreetMap junction service unavailable: {last_error}")
    ways = [el for el in payload.get("elements", []) if el.get("type") == "way" and el.get("tags", {}).get("highway")]
    node_map: dict[int, dict[str, Any]] = {}
    for element in payload.get("elements", []):
        if element.get("type") != "node" or "lat" not in element or "lon" not in element:
            continue
        node_id = int(element["id"])
        existing = node_map.get(node_id, {})
        merged = {**existing, **element}
        merged["tags"] = {**(existing.get("tags") or {}), **(element.get("tags") or {})}
        node_map[node_id] = merged
    nodes = list(node_map.values())
    way_refs: dict[int, list[dict[str, Any]]] = {}
    for way in ways:
        tags = way.get("tags") or {}
        info = {"id": int(way["id"]), "name": tags.get("name") or tags.get("ref") or "Unnamed road"}
        for ref in way.get("nodes", []):
            way_refs.setdefault(int(ref), []).append(info)
    result: list[dict[str, Any]] = []
    for node in nodes:
        tags = node.get("tags") or {}
        node_id = int(node["id"])
        attached = way_refs.get(node_id, [])
        highway_tag = tags.get("highway")
        signal_type = highway_tag in {"traffic_signals", "stop", "mini_roundabout"}
        road_names = sorted({w["name"] for w in attached if w["name"] != "Unnamed road"})
        is_intersection = len(attached) >= 3 or (len(attached) >= 2 and len(road_names) >= 2)
        # Green Corridor alerts are only for explicitly tagged traffic signals.
        # Ordinary road intersections and stop/roundabout nodes are not traffic lights.
        if highway_tag != "traffic_signals":
            continue
        kind = "TRAFFIC_SIGNAL"
        name = tags.get("name") or tags.get("ref") or ("Junction: " + " × ".join(road_names[:3]) if road_names else f"Bagalkot {kind.replace('_', ' ').title()} #{node_id}")
        result.append({"id": f"osm-node-{node_id}", "osm_id": node_id, "name": name, "kind": kind,
            "latitude": float(node["lat"]), "longitude": float(node["lon"]), "road_names": road_names[:4],
            "source": "OpenStreetMap", "osm_url": f"https://www.openstreetmap.org/node/{node_id}",
            "signal_verified_in_osm": kind == "TRAFFIC_SIGNAL"})
    result.sort(key=lambda item: (item["kind"] != "TRAFFIC_SIGNAL", item["name"].lower()))
    _BAGALKOT_JUNCTION_CACHE["fetched_at"] = now
    _BAGALKOT_JUNCTION_CACHE["items"] = result
    return result


@router.get("/green-corridor/bagalkot/junctions")
def bagalkot_junction_inventory(refresh: bool = False):
    items = _load_bagalkot_osm_junctions(force=refresh)
    osm_items = items
    candidates = [{"id": "tender-" + str(i + 1), "name": name,
        "kind": "TENDER_LISTED_CANDIDATE", "latitude": None, "longitude": None,
        "source": "Bagalkot 2024 tender location list", "tender_listed": True,
        "operational_status": "NOT_VERIFIED", "coordinates_status": "PENDING_VERIFIED_COORDINATES",
        "note": "Tender-listed candidate only; confirm the installed signal and exact map pin before route matching."}
        for i, name in enumerate(BAGALKOT_TENDER_CANDIDATES)]
    # OSM results are retained separately; candidate names are not falsely geolocated.
    combined = candidates + osm_items
    return {"city": "Bagalkot", "state": "Karnataka", "country": "India",
        "bbox": {"south": BAGALKOT_BBOX[0], "west": BAGALKOT_BBOX[1], "north": BAGALKOT_BBOX[2], "east": BAGALKOT_BBOX[3]},
        "count": len(combined), "tender_candidate_count": len(candidates),
        "coordinates_pending_count": len(candidates),
        "traffic_signal_count": sum(x["kind"] == "TRAFFIC_SIGNAL" for x in osm_items),
        "junction_count": sum(x["kind"] != "TRAFFIC_SIGNAL" for x in osm_items),
        "fetched_at": _BAGALKOT_JUNCTION_CACHE["fetched_at"].isoformat() if _BAGALKOT_JUNCTION_CACHE["fetched_at"] else None,
        "source": "Bagalkot 2024 tender candidate list + live OpenStreetMap Overpass features",
        "coverage_note": "Eight Bagalkot tender-listed names are provided as named-place candidates. The frontend resolves only confident Bagalkot place-name matches and route-matches them before pre-alerts. OpenStreetMap contributes only explicitly tagged traffic-signal nodes; generic road intersections are excluded.", "junctions": combined}


@router.post("/green-corridor/pre-alert")
def send_junction_pre_alert(body: JunctionPreAlertIn):
    alert_id = f"JPA-{body.journey_id}-{body.junction_id}"[:190]
    created = datetime.now(timezone.utc).isoformat()
    payload = body.model_dump()
    payload.update({"alert_id": alert_id, "created_at": created,
        "status": "DELIVERED_TO_PULSEROUTE_JUNCTION_RECEIVER", "receiver_id": f"BAGALKOT-{body.junction_id}"[:150],
        "delivery_channel": "PulseRoute backend software receiver", "physical_signal_controller_connected": False,
        "message": "Ambulance approaching mapped junction. Prepare priority handling according to authorised traffic-control procedure."})
    detail = (f"{body.junction_name} ({body.junction_type}) · ambulance {body.ambulance_id} · {body.distance_m:.0f} m away · "
              f"ETA {body.eta_seconds:.0f} s · coordinates {body.latitude:.6f}, {body.longitude:.6f} · receiver {payload['receiver_id']}")
    with db_session() as db:
        db.execute("INSERT INTO events(id,type,detail,time,journey_id,payload) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
            (alert_id, "Junction pre-alert sent", detail, created, body.journey_id, json.dumps(payload, ensure_ascii=False)))
        row = db.execute("SELECT id,type,detail,time,journey_id,payload FROM events WHERE id=%s", (alert_id,)).fetchone()
    return {"sent": True, "duplicate": row["time"] != created, "alert": json.loads(row["payload"] or "{}"),
        "note": "Alert stored and delivered to the PulseRoute software junction receiver. No physical roadside signal controller was contacted."}

class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=4000)

class ChatIn(BaseModel):
    # Keep the API strict enough to protect the model, while tolerating older
    # browser chat history by normalizing it before validation.
    model_config = {"extra": "ignore"}
    message: str = Field(min_length=1, max_length=2000)
    context: dict[str, Any] = Field(default_factory=dict)
    history: list[ChatMessage] = Field(default_factory=list, max_length=24)

@router.get("/health")
def api_health():
    try:
        with db_session() as db:
            db.execute("SELECT 1")
        return {"status":"healthy", "database":"PostgreSQL connected"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}")

@router.get("/events")
def get_events(limit: int = 500):
    with db_session() as db:
        rows = db.execute("SELECT id,type,detail,time,journey_id,payload FROM events ORDER BY time DESC LIMIT %s", (max(1,min(limit,1000)),)).fetchall()
    return [{"id":r["id"],"type":r["type"],"detail":r["detail"],"time":r["time"],"journeyId":r["journey_id"],"payload":json.loads(r["payload"] or "{}" )} for r in rows]

@router.post("/events")
def save_event(event: EventIn):
    stamp = event.time or datetime.now(timezone.utc).isoformat()
    with db_session() as db:
        db.execute("INSERT INTO events(id,type,detail,time,journey_id,payload) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET type=EXCLUDED.type, detail=EXCLUDED.detail, time=EXCLUDED.time, journey_id=EXCLUDED.journey_id, payload=EXCLUDED.payload",(event.id,event.type,event.detail,stamp,event.journeyId,json.dumps(event.payload)))
    return {"saved": True, "id": event.id}

@router.delete("/events")
def delete_events():
    with db_session() as db: db.execute("DELETE FROM events")
    return {"deleted": True}

@router.get("/ai/status")
def ai_status():
    return {
        "provider": "Gemini API",
        "model": GEMINI_MODEL,
        "configured": bool(GEMINI_API_KEY),
        "mode": "gemini" if GEMINI_API_KEY else "not_configured",
        "message": "Cloud AI configured" if GEMINI_API_KEY else "Add GEMINI_API_KEY to backend/.env. Ollama is not required."
    }

@router.post("/ai/chat")
def ai_chat(body: ChatIn):
    if not GEMINI_API_KEY:
        raise HTTPException(status_code=503, detail="Cloud AI is not configured. Add GEMINI_API_KEY to backend/.env and restart the backend. No local model is required.")
    system = (
        "You are Pulse AI, the operational assistant for the PulseRoute ambulance-routing and hospital-coordination prototype. "
        "Answer the user's actual question directly and concisely, using only the supplied application context. "
        "When a value is present in context, use it accurately; when absent, say it is unavailable and explain which application action/data is needed. "
        "Never substitute a guessed hospital, patient, ETA, coordinate, alert status, route, or vital sign. "
        "Clearly distinguish current application state, stored records, simulated/demo values, routing-provider estimates, and verified live data. "
        "This prototype does not have live traffic feeds, live hospital capacity, external hospital delivery confirmation, or physical traffic-signal control unless context explicitly says otherwise. "
        "Do not claim a hospital received an alert merely because a demo alert was stored. "
        "For routing, explain the supplied distance, ETA, route-selection reason, incident status, and alternatives only when present in context. "
        "If asked about destination hospital, use the active dispatch destination first, then the selected hospital; if neither is known, say so. "
        "For patient information, use supplied patient records and label simulated vitals. Never diagnose or recommend treatment. "
        "Do not claim tools or actions were executed unless the context confirms them. Prefer a helpful answer over generic disclaimers."
    )
    content = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [
            {"role": "user", "parts": [{"text": "Context: " + json.dumps(body.context, ensure_ascii=False, separators=(",", ":"))[:7000] + "\nQuestion: " + body.message + ("\nRecent chat: " + json.dumps([{"role": m.role, "content": m.content[:500]} for m in body.history[-4:]], ensure_ascii=False, separators=(",", ":")) if body.history else "")}]}
        ],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 300, "thinkingConfig": {"thinkingBudget": 0}}
    }
    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            params={"key": GEMINI_API_KEY}, json=content, timeout=(5, 55)
        )
        if response.status_code >= 400:
            detail = "Cloud AI request failed. Check the API key, model access, and usage limits."
            try:
                detail = response.json().get("error", {}).get("message", detail)[:300]
            except Exception:
                pass
            raise HTTPException(status_code=502, detail=detail)
        data = response.json()
        answer = "".join(part.get("text", "") for part in data.get("candidates", [{}])[0].get("content", {}).get("parts", [])).strip()
        if not answer:
            raise HTTPException(status_code=502, detail="Cloud AI returned an empty response. Please retry.")
        return {"answer": answer, "mode": "gemini", "provider": "Gemini API", "model": GEMINI_MODEL}
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="Cloud AI timed out while waiting for Gemini. Pulse AI now sends a smaller context; please retry once. Patient Details can be shown directly from the app without cloud AI.") from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="Could not connect to the cloud AI service. Check internet access and retry.") from exc

class HospitalAlertIn(BaseModel):
    hospital_id: str | None = None
    hospital_name: str = Field(min_length=1, max_length=200)
    journey_id: str | None = None
    eta_minutes: float | None = Field(default=None, ge=0, le=10000)
    route: dict[str, Any] = Field(default_factory=dict)
    patient_report: dict[str, Any] = Field(default_factory=dict)
    source_label: str = "SIMULATED / OPERATOR-SUBMITTED"

@router.post("/hospital/alerts")
def create_hospital_alert(body: HospitalAlertIn):
    alert_id = "HOSP-" + __import__("uuid").uuid4().hex[:10].upper()
    created = datetime.now(timezone.utc).isoformat()
    payload = body.model_dump()
    payload["alert_id"] = alert_id
    payload["created_at"] = created
    payload["status"] = "PRE-ALERT SENT (DEMO)"
    with db_session() as db:
        db.execute("INSERT INTO hospital_alerts(id,created_at,status,hospital_name,patient_name,payload) VALUES(%s,%s,%s,%s,%s,%s)", (
            alert_id, created, payload["status"], body.hospital_name,
            str(body.patient_report.get("name") or "Not provided"), json.dumps(payload, ensure_ascii=False)
        ))
    return {"saved": True, "alert": payload, "note": "Stored in this PulseRoute demo database; no external hospital system was contacted."}

@router.get("/hospital/alerts")
def get_hospital_alerts(limit: int = 100):
    with db_session() as db:
        rows = db.execute("SELECT payload FROM hospital_alerts ORDER BY created_at DESC LIMIT %s", (max(1, min(limit, 500)),)).fetchall()
    return {"alerts": [json.loads(row["payload"]) for row in rows]}

@router.patch("/hospital/alerts/{alert_id}/status")
def update_hospital_alert_status(alert_id: str, status: str):
    allowed = {"ACKNOWLEDGED", "PREPARING", "ARRIVED", "CLOSED"}
    if status not in allowed:
        raise HTTPException(status_code=400, detail=f"Status must be one of: {', '.join(sorted(allowed))}")
    with db_session() as db:
        row = db.execute("SELECT payload FROM hospital_alerts WHERE id=%s", (alert_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Hospital alert not found")
        payload = json.loads(row["payload"])
        payload["status"] = status
        payload["last_updated_at"] = datetime.now(timezone.utc).isoformat()
        db.execute("UPDATE hospital_alerts SET status=%s, payload=%s WHERE id=%s", (status, json.dumps(payload, ensure_ascii=False), alert_id))
    return {"updated": True, "alert": payload}
