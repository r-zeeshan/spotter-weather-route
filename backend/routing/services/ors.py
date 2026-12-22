"""OpenRouteService client: geocoding and truck (driving-hgv) routing.

ORS only returns `alternative_routes` for trips up to ~100 km. For longer
trips we build alternatives ourselves by forcing the route through a detour
waypoint offset sideways from the trip's midpoint, then keep the ones that
are genuinely different from what we already have.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from .geo import METERS_PER_MILE, LonLat, haversine_mi, offset_point

# api.openrouteservice.org was retired in Nov 2026; services moved under api.heigit.org.
ROUTING_BASE = "https://api.heigit.org/openrouteservice"
GEOCODE_BASE = "https://api.heigit.org/pelias/v1"
TIMEOUT = 25
LBS_PER_TONNE = 2204.62


class RoutingError(Exception):
    pass


@dataclass
class RawRoute:
    coords: list[LonLat]
    distance_mi: float
    duration_s: float
    steps: list[dict]
    via: str  # "primary", "ors-alternative" or "detour"


def _headers() -> dict:
    key = settings.ORS_API_KEY
    if not key:
        raise RoutingError("ORS_API_KEY is not configured on the server.")
    return {"Authorization": key, "Content-Type": "application/json"}


def _request(method: str, url: str, **kwargs) -> requests.Response:
    try:
        return requests.request(method, url, headers=_headers(), timeout=TIMEOUT, **kwargs)
    except requests.RequestException as e:
        raise RoutingError("The routing service is not responding. Please try again.") from e


def geocode(text: str) -> list[dict]:
    key = f"geo:{text.lower().strip()}"
    if (hit := cache.get(key)) is not None:
        return hit
    resp = _request(
        "GET",
        f"{GEOCODE_BASE}/autocomplete",
        params={"text": text, "boundary.country": "US,CA", "layers": "locality,address,venue,county", "size": 6},
    )
    if resp.status_code != 200:
        raise RoutingError(f"Geocoding failed ({resp.status_code}).")
    out = [
        {"label": f["properties"].get("label"), "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]}
        for f in resp.json().get("features", [])
    ]
    cache.set(key, out, 60 * 60 * 24)
    return out


SNAP_M = 5000  # ~3 mi


def _directions(points: list[LonLat], load_lbs: float, alternatives: bool) -> list[RawRoute]:
    body: dict = {
        "coordinates": [list(p) for p in points],
        "instructions": True,
        "geometry_simplify": False,
        "options": {
            "vehicle_type": "hgv",
            # Gross weight in tonnes: lets ORS avoid weight-restricted roads.
            "profile_params": {"restrictions": {"weight": round(load_lbs / LBS_PER_TONNE + 15, 1)}},
        },
    }
    # City-level picks (a geocoded centroid) can sit far from any road a truck
    # may use, so origin/destination snap within SNAP_M. Detour waypoints are
    # arbitrary points in open country and may snap at any distance (-1).
    body["radiuses"] = [SNAP_M] + [-1] * (len(points) - 2) + [SNAP_M]
    if alternatives:
        body["alternative_routes"] = {"target_count": 3, "weight_factor": 1.6, "share_factor": 0.6}
    resp = _request("POST", f"{ROUTING_BASE}/v2/directions/driving-hgv/geojson", json=body)
    if resp.status_code != 200:
        try:
            msg = resp.json()["error"]["message"]
        except Exception:
            msg = resp.text[:200]
        raise RoutingError(f"Routing failed: {msg}")
    routes = []
    for feat in resp.json()["features"]:
        props = feat["properties"]
        steps = [s for seg in props.get("segments", []) for s in seg.get("steps", [])]
        routes.append(
            RawRoute(
                coords=[(c[0], c[1]) for c in feat["geometry"]["coordinates"]],
                distance_mi=props["summary"]["distance"] / METERS_PER_MILE,
                duration_s=props["summary"]["duration"],
                steps=steps,
                via="primary",
            )
        )
    return routes


def _too_similar(a: RawRoute, b: RawRoute) -> bool:
    """Same route if lengths are within 2% and their midpoints nearly coincide."""
    if abs(a.distance_mi - b.distance_mi) / max(a.distance_mi, 1) > 0.02:
        return False
    ma, mb = a.coords[len(a.coords) // 2], b.coords[len(b.coords) // 2]
    return haversine_mi(ma, mb) < 5


def _cell_deg(straight_mi: float) -> float:
    """Corridor grid for overlap checks: ~2.5 mi on long trips, finer on short ones."""
    return min(max(straight_mi / 25000, 0.004), 0.04)


def _cells(route: RawRoute, cell: float) -> set[tuple[int, int]]:
    return {(round(lon / cell), round(lat / cell)) for lon, lat in route.coords}


def _shared_fraction(cand: RawRoute, kept_cells: set[tuple[int, int]], cell: float) -> float:
    """Share of the candidate's vertices lying on (or right next to) a kept route."""
    near = 0
    for lon, lat in cand.coords:
        x, y = round(lon / cell), round(lat / cell)
        if any((x + dx, y + dy) in kept_cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            near += 1
    return near / max(len(cand.coords), 1)


def get_routes(origin: LonLat, dest: LonLat, load_lbs: float, want: int = 3) -> list[RawRoute]:
    straight = haversine_mi(origin, dest)
    routes: list[RawRoute] = []

    if straight < 55:  # ORS alternative_routes limit is 100 km of route
        try:
            found = _directions([origin, dest], load_lbs, alternatives=True)
            for r in found:
                if not any(_too_similar(r, kept) for kept in routes):
                    r.via = "ors-alternative" if routes else "primary"
                    routes.append(r)
        except RoutingError:
            routes = []
    if not routes:
        routes = _directions([origin, dest], load_lbs, alternatives=False)

    # Detours: push the midpoint sideways. Candidates are requested in pairs
    # (left + right) concurrently; later, wider pairs only if still short.
    base = max(min(straight * 0.12, 90), 8)
    pairs = [((0.5, 1), (0.5, -1)), ((0.35, 1.6), (0.65, -1.6)), ((0.5, 2.2), (0.5, -2.2))]

    def detour(spec: tuple[float, float]) -> RawRoute | None:
        frac, mult = spec
        try:
            return _directions([origin, offset_point(origin, dest, frac, base * mult), dest], load_lbs, alternatives=False)[0]
        except RoutingError:
            return None  # waypoint landed somewhere unroutable (lake, border...)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for pair in pairs:
            if len(routes) >= want:
                break
            for cand in pool.map(detour, pair):
                if cand is None or len(routes) >= want:
                    continue
                if cand.distance_mi > routes[0].distance_mi * 1.6:
                    continue  # absurd detour, not a real option
                if any(_too_similar(cand, r) for r in routes):
                    continue
                # A detour that mostly rides an existing route with a small
                # wiggle (waypoint snapped onto a side road) isn't a real choice.
                cell = _cell_deg(straight)
                if any(_shared_fraction(cand, _cells(r, cell), cell) > 0.8 for r in routes):
                    continue
                cand.via = "detour"
                routes.append(cand)

    return routes[:want]
