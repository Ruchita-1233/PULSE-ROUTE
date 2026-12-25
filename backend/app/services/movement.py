
from math import radians, sin, cos, asin, sqrt

from app.services.routing import (
    find_shortest_route,
    find_real_world_route,
    ROAD_NETWORK,
)

# In-memory sessions reset when the backend restarts.
MOVEMENT_SESSIONS = {}
REAL_WORLD_MOVEMENT_SESSIONS = {}

AMBULANCE_SPEED_KMH = 40.0


# --------------------------------------------------
# SIMULATED MOVEMENT
# --------------------------------------------------

def _remaining_distance(route, current_index):
    remaining = 0.0

    for i in range(current_index, len(route) - 1):
        remaining += ROAD_NETWORK[route[i]][route[i + 1]]

    return round(remaining, 2)


def _movement_snapshot(ambulance_id, session):
    route = session["route"]
    index = session["current_index"]
    current_node = route[index]

    next_node = route[index + 1] if index < len(route) - 1 else None
    remaining_distance = _remaining_distance(route, index)

    return {
        "ambulance_id": ambulance_id,
        "current_node": current_node,
        "next_node": next_node,
        "route": route,
        "distance_km": session["distance_km"],
        "remaining_distance_km": remaining_distance,
        "estimated_time_minutes": round(
            remaining_distance / AMBULANCE_SPEED_KMH * 60, 2
        ),
        "movement_status": "MOVING" if next_node is not None else "ARRIVED",
    }


def simulate_ambulance_movement(
    ambulance_id: int,
    start: str,
    destination: str,
):
    result = find_shortest_route(start, destination)

    session = {
        "route": result["route"],
        "current_index": 0,
        "distance_km": result["distance_km"],
    }

    MOVEMENT_SESSIONS[ambulance_id] = session
    return _movement_snapshot(ambulance_id, session)


def advance_ambulance_movement(ambulance_id: int):
    session = MOVEMENT_SESSIONS.get(ambulance_id)

    if session is None:
        raise ValueError(
            "No active movement session. Call /movement/simulate first."
        )

    if session["current_index"] < len(session["route"]) - 1:
        session["current_index"] += 1

    return _movement_snapshot(ambulance_id, session)



def get_green_corridor_status(ambulance_id: int):
    # Check whether the ambulance is using a real-world route.
    real_session = REAL_WORLD_MOVEMENT_SESSIONS.get(ambulance_id)

    if real_session is not None:
        index = real_session["current_index"]
        coordinates = real_session["coordinates"]

        current_location = coordinates[index]
        arrived = index >= len(coordinates) - 1

        next_location = (
            coordinates[index + 1]
            if not arrived
            else None
        )

        return {
            "ambulance_id": ambulance_id,
            "movement_mode": "REAL_WORLD",
            "current_node": "REAL_WORLD_ROUTE",
            "next_node": "REAL_WORLD_ROUTE" if not arrived else None,
            "current_location": {
                "longitude": current_location[0],
                "latitude": current_location[1],
            },
            "next_location": (
                {
                    "longitude": next_location[0],
                    "latitude": next_location[1],
                }
                if next_location is not None
                else None
            ),
            "green_corridor_active": not arrived,
            "priority_junction": None,
            "signals": {},
            "signal_control_note": (
                "Real-world route simulation only; "
                "actual traffic signals are not controlled."
            ),
            "movement_status": "ARRIVED" if arrived else "MOVING",
        }

    # Otherwise, use the existing fixed-route simulation.
    session = MOVEMENT_SESSIONS.get(ambulance_id)

    if session is None:
        raise ValueError(
            "No active movement session. "
            "Call /movement/simulate or /movement/real-world-start first."
        )

    route = session["route"]
    index = session["current_index"]
    current_node = route[index]
    next_node = route[index + 1] if index + 1 < len(route) else None
    arrived = index >= len(route) - 1

    junctions = ["J1", "J2", "J3"]

    signals = {
        junction: (
            "GREEN_PRIORITY"
            if not arrived and junction == next_node
            else "NORMAL"
        )
        for junction in junctions
    }

    return {
        "ambulance_id": ambulance_id,
        "movement_mode": "FIXED_SIMULATION",
        "current_node": current_node,
        "next_node": next_node,
        "green_corridor_active": not arrived,
        "priority_junction": (
            next_node if next_node in junctions else None
        ),
        "signals": signals,
        "movement_status": "ARRIVED" if arrived else "MOVING",
    }

# --------------------------------------------------
# DISTANCE HELPER
# --------------------------------------------------

def _haversine_km(point_a, point_b):
    """Straight-line distance between two [longitude, latitude] points."""
    lon1, lat1 = point_a
    lon2, lat2 = point_b

    lat1 = radians(lat1)
    lat2 = radians(lat2)
    delta_lat = lat2 - lat1
    delta_lon = radians(lon2 - lon1)

    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2
    )

    return 6371.0 * 2 * asin(sqrt(min(1.0, a)))


# --------------------------------------------------
# REAL-WORLD MOVEMENT
# --------------------------------------------------

def start_real_world_movement(
    ambulance_id: int,
    hospital_id: int,
    start_latitude: float,
    start_longitude: float,
    destination_latitude: float,
    destination_longitude: float,
):
    route = find_real_world_route(
        start_latitude=start_latitude,
        start_longitude=start_longitude,
        destination_latitude=destination_latitude,
        destination_longitude=destination_longitude,
    )

    geometry = route["geometry"]["coordinates"]

    if len(geometry) < 2:
        raise ValueError("The route does not contain enough coordinates.")

    # Cumulative geometric distance for consistent progress calculations.
    cumulative = [0.0]

    for i in range(1, len(geometry)):
        cumulative.append(
            cumulative[-1]
            + _haversine_km(geometry[i - 1], geometry[i])
        )

    total_geometry_km = cumulative[-1]

    if total_geometry_km <= 0:
        raise ValueError("The route geometry has zero length.")

    session = {
        "hospital_id": hospital_id,
        "coordinates": geometry,
        "cumulative_geometry_km": cumulative,
        "total_geometry_km": total_geometry_km,
        "current_index": 0,
        "distance_km": route["distance_km"],
        "duration_minutes": route["duration_minutes"],
        "junctions": route.get("junctions", []),
    }

    REAL_WORLD_MOVEMENT_SESSIONS[ambulance_id] = session

    # Avoid keeping two competing sessions for the same ambulance.
    MOVEMENT_SESSIONS.pop(ambulance_id, None)

    return {
        "ambulance_id": ambulance_id,
        "hospital_id": hospital_id,
        "distance_km": session["distance_km"],
        "estimated_time_minutes": session["duration_minutes"],
        "total_route_points": len(geometry),
        "current_location": {
            "longitude": geometry[0][0],
            "latitude": geometry[0][1],
        },
        "movement_status": "MOVING",
    }


def advance_real_world_movement(ambulance_id: int):
    session = REAL_WORLD_MOVEMENT_SESSIONS.get(ambulance_id)

    if session is None:
        raise ValueError(
            "No real-world movement session. Start movement first."
        )

    coordinates = session["coordinates"]
    cumulative = session["cumulative_geometry_km"]
    index = session["current_index"]

    if index < len(coordinates) - 1:
        # Advance along the real route geometry in bounded chunks. One point per
        # click can take hours on long routes; ~35 ticks gives a more responsive demo
        # journey while still following the returned road geometry in order.
        step = max(1, (len(coordinates) - 1) // 35)
        index = min(len(coordinates) - 1, index + step)
        session["current_index"] = index

    total_geometry_km = session["total_geometry_km"]
    travelled_geometry_km = cumulative[index]

    progress = min(
        1.0,
        max(0.0, travelled_geometry_km / total_geometry_km),
    )

    arrived = index >= len(coordinates) - 1
    total_road_km = session["distance_km"]

    remaining_distance = (
        0.0 if arrived else total_road_km * (1.0 - progress)
    )
    remaining_minutes = (
        0.0
        if arrived
        else session["duration_minutes"] * (1.0 - progress)
    )

    progress_percent = round(progress * 100, 2)
    junctions = session.get("junctions", [])
    upcoming = []
    if junctions:
        total_points = max(1, len(coordinates) - 1)
        for j_idx, junction in enumerate(junctions):
            j_lon, j_lat = junction["longitude"], junction["latitude"]
            closest_i = min(range(len(coordinates)), key=lambda k: (coordinates[k][0]-j_lon)**2 + (coordinates[k][1]-j_lat)**2)
            j_progress = closest_i / total_points * 100
            if j_progress >= progress_percent - 1:
                upcoming.append({**junction, "progress_percent": round(j_progress, 2), "junction_number": j_idx + 1})
    active = upcoming[:3] if not arrived else []
    signals = [{**j, "signal_state": "GREEN_PRIORITY"} for j in active]
    return {"ambulance_id": ambulance_id, "hospital_id": session["hospital_id"],
        "current_location": {"longitude": coordinates[index][0], "latitude": coordinates[index][1]},
        "progress_percent": progress_percent, "distance_km": total_road_km,
        "remaining_distance_km": round(remaining_distance, 2), "estimated_time_minutes": round(remaining_minutes, 2),
        "movement_status": "ARRIVED" if arrived else "MOVING", "route_junctions": junctions,
        "upcoming_junctions": upcoming[:3], "simulated_priority_signals": signals,
        "signal_control_note": "Simulated signal priority at route maneuvers only; physical traffic signals are not connected."}


# --------------------------------------------------
# HOSPITAL PRE-ALERT CALCULATION
# --------------------------------------------------

def generate_hospital_pre_alert(
    ambulance_id: int,
    hospital_id: int,
):
    # Use real-world movement when available.
    real_session = REAL_WORLD_MOVEMENT_SESSIONS.get(ambulance_id)

    if real_session is not None:
        if real_session["hospital_id"] != hospital_id:
            raise ValueError(
                "The active real-world movement is linked to a different hospital."
            )

        coordinates = real_session["coordinates"]
        cumulative = real_session["cumulative_geometry_km"]
        index = real_session["current_index"]

        progress = min(
            1.0,
            max(
                0.0,
                cumulative[index] / real_session["total_geometry_km"],
            ),
        )

        arrived = index >= len(coordinates) - 1

        remaining_distance = (
            0.0
            if arrived
            else real_session["distance_km"] * (1.0 - progress)
        )
        eta_minutes = (
            0.0
            if arrived
            else real_session["duration_minutes"] * (1.0 - progress)
        )

        return {
            "ambulance_id": ambulance_id,
            "hospital_id": hospital_id,
            "alert_type": "AMBULANCE_ARRIVAL",
            "current_node": "REAL_WORLD_ROUTE",
            "route": [],
            "current_location": {
                "longitude": coordinates[index][0],
                "latitude": coordinates[index][1],
            },
            "remaining_distance_km": round(remaining_distance, 2),
            "estimated_time_minutes": round(eta_minutes, 2),
            "alert_status": "ARRIVED" if arrived else "PRE_ALERT",
            "message": (
                "Ambulance has arrived at the hospital."
                if arrived
                else "Prepare emergency services for the incoming ambulance."
            ),
        }

    # Fall back to the original simulated movement.
    session = MOVEMENT_SESSIONS.get(ambulance_id)

    if session is None:
        raise ValueError(
            "No active simulated or real-world movement session."
        )

    route = session["route"]
    index = session["current_index"]
    current_node = route[index]

    arrived = index >= len(route) - 1
    remaining_distance = _remaining_distance(route, index)
    eta_minutes = round(
        remaining_distance / AMBULANCE_SPEED_KMH * 60, 2
    )

    return {
        "ambulance_id": ambulance_id,
        "hospital_id": hospital_id,
        "alert_type": "AMBULANCE_ARRIVAL",
        "current_node": current_node,
        "route": route,
        "remaining_distance_km": remaining_distance,
        "estimated_time_minutes": eta_minutes,
        "alert_status": "ARRIVED" if arrived else "PRE_ALERT",
        "message": (
            "Ambulance has arrived at the hospital."
            if arrived
            else "Prepare emergency services for the incoming ambulance."
        ),
    }
