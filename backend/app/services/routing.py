
import heapq
import requests

# Road network: each junction is connected to nearby junctions.
# The number represents the road distance in kilometers.
ROAD_NETWORK = {
    "AMBULANCE_START": {
        "J1": 2.0,
        "J2": 4.0,
    },
    "J1": {
        "AMBULANCE_START": 2.0,
        "J2": 1.0,
        "J3": 3.0,
    },
    "J2": {
        "AMBULANCE_START": 4.0,
        "J1": 1.0,
        "J3": 1.0,
    },
    "J3": {
        "J1": 3.0,
        "J2": 1.0,
        "HOSPITAL": 2.0,
    },
    "HOSPITAL": {
        "J3": 2.0,
    },
}


def find_shortest_route(start: str, destination: str):
    if start not in ROAD_NETWORK or destination not in ROAD_NETWORK:
        raise ValueError("Start or destination is not in the road network.")

    distances = {node: float("inf") for node in ROAD_NETWORK}
    previous = {node: None for node in ROAD_NETWORK}

    distances[start] = 0
    priority_queue = [(0, start)]

    while priority_queue:
        current_distance, current_node = heapq.heappop(priority_queue)

        if current_distance > distances[current_node]:
            continue

        if current_node == destination:
            break

        for neighbor, road_distance in ROAD_NETWORK[current_node].items():
            new_distance = current_distance + road_distance

            if new_distance < distances[neighbor]:
                distances[neighbor] = new_distance
                previous[neighbor] = current_node
                heapq.heappush(
                    priority_queue,
                    (new_distance, neighbor),
                )

    if distances[destination] == float("inf"):
        raise ValueError("No route found.")

    route = []
    current_node = destination

    while current_node is not None:
        route.append(current_node)
        current_node = previous[current_node]

    route.reverse()

    return {
        "route": route,
        "distance_km": round(distances[destination], 2),
    }


def find_real_world_route(
    start_latitude: float,
    start_longitude: float,
    destination_latitude: float,
    destination_longitude: float,
):
    """
    Calculate a driving route between two GPS coordinates using OSRM.
    Coordinates are supplied as latitude, longitude; OSRM expects longitude, latitude.
    """

    coordinates = (
        f"{start_longitude},{start_latitude};"
        f"{destination_longitude},{destination_latitude}"
    )

    url = f"https://router.project-osrm.org/route/v1/driving/{coordinates}"

    try:
        response = requests.get(
            url,
            params={
                "overview": "full",
                "geometries": "geojson",
                "steps": "true",
                "alternatives": "3",
            },
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as error:
        raise ValueError(
            "The routing service is unavailable. Please try again."
        ) from error

    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError(
            "No driving route found between the selected locations."
        )

    # OSRM normally ranks routes by travel time. For this project requirement,
    # choose the minimum-distance route among the alternatives OSRM returns.
    # This is the shortest returned driving route, not a proof of the globally
    # shortest path if the public routing service does not return every option.
    route = min(data["routes"], key=lambda candidate: candidate["distance"])

    junctions = []
    for leg in route.get("legs", []):
        for step in leg.get("steps", []):
            maneuver = step.get("maneuver", {})
            location = maneuver.get("location")
            if location and len(location) >= 2:
                junctions.append({"longitude": float(location[0]), "latitude": float(location[1]),
                    "instruction": maneuver.get("type", "continue"), "modifier": maneuver.get("modifier"),
                    "road_name": step.get("name") or "Unnamed road", "distance_m": round(float(step.get("distance", 0)), 1)})
    return {"distance_km": round(route["distance"] / 1000, 2), "duration_minutes": round(route["duration"] / 60, 2),
        "geometry": route["geometry"], "legs": route.get("legs", []), "junctions": junctions,
        "route_selection": "shortest_distance_among_osrm_alternatives", "alternatives_considered": len(data["routes"])}
