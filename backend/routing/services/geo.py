"""Polyline math: distances, timing along a route, and checkpoint sampling."""

import math
from dataclasses import dataclass

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

LonLat = tuple[float, float]


def haversine_mi(a: LonLat, b: LonLat) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(h))


def cumulative_miles(coords: list[LonLat]) -> list[float]:
    out = [0.0]
    for i in range(1, len(coords)):
        out.append(out[-1] + haversine_mi(coords[i - 1], coords[i]))
    return out


def vertex_times(coords: list[LonLat], cum_mi: list[float], steps: list[dict], total_s: float) -> list[float]:
    """Seconds from departure at each vertex.

    ORS steps give a duration for a vertex range [i, j]. Within a step, time is
    spread by distance, so a slow city step and a fast interstate step keep their
    own speeds. Without steps we fall back to a constant average speed.
    """
    n = len(coords)
    times = [0.0] * n
    if not steps:
        total_mi = cum_mi[-1] or 1.0
        return [total_s * d / total_mi for d in cum_mi]

    t = 0.0
    for step in steps:
        i, j = step["way_points"]
        span = cum_mi[j] - cum_mi[i]
        for k in range(i, j + 1):
            frac = (cum_mi[k] - cum_mi[i]) / span if span > 0 else 1.0
            times[k] = t + step["duration"] * frac
        t += step["duration"]
    # Guard against non-monotonic times from odd step data.
    for k in range(1, n):
        times[k] = max(times[k], times[k - 1])
    return times


@dataclass(frozen=True)
class Sample:
    lon: float
    lat: float
    mile: float  # distance from origin
    seconds: float  # travel time from departure
    segment_mi: float  # route miles this checkpoint represents


def sample_route(coords: list[LonLat], times: list[float], interval_mi: float) -> list[Sample]:
    """Checkpoints at the origin, every `interval_mi`, and the destination.

    Each checkpoint stands for the stretch of road from itself to the next
    checkpoint; the destination checkpoint covers 0 miles. So segment_mi sums
    to the route length, which is what "Severe miles" counts.
    """
    cum = cumulative_miles(coords)
    total = cum[-1]
    targets = [0.0]
    d = interval_mi
    while d < total - 1e-6:
        targets.append(d)
        d += interval_mi
    if total - targets[-1] > 1e-6:
        targets.append(total)

    samples: list[Sample] = []
    k = 0
    for idx, target in enumerate(targets):
        while k < len(cum) - 2 and cum[k + 1] < target:
            k += 1
        seg = cum[k + 1] - cum[k] if k + 1 < len(cum) else 0.0
        f = (target - cum[k]) / seg if seg > 0 else 0.0
        f = min(max(f, 0.0), 1.0)
        nxt = k + 1 if k + 1 < len(coords) else k
        lon = coords[k][0] + (coords[nxt][0] - coords[k][0]) * f
        lat = coords[k][1] + (coords[nxt][1] - coords[k][1]) * f
        sec = times[k] + (times[nxt] - times[k]) * f
        if idx + 1 < len(targets):
            seg_mi = targets[idx + 1] - target
        else:
            seg_mi = 0.0
        samples.append(Sample(lon, lat, target, sec, seg_mi))
    return samples


def simplify(coords: list[LonLat], tol_deg: float) -> list[LonLat]:
    """Ramer-Douglas-Peucker (iterative) for the drawn line only; sampling and
    ETAs always use the full-resolution geometry."""
    if len(coords) < 3:
        return list(coords)
    keep = [False] * len(coords)
    keep[0] = keep[-1] = True
    stack = [(0, len(coords) - 1)]
    tol2 = tol_deg * tol_deg
    while stack:
        a, b = stack.pop()
        ax, ay = coords[a]
        bx, by = coords[b]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        worst, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = coords[i]
            t = ((px - ax) * dx + (py - ay) * dy) / seg2 if seg2 else 0.0
            t = min(max(t, 0.0), 1.0)
            ex, ey = ax + t * dx - px, ay + t * dy - py
            d2 = ex * ex + ey * ey
            if d2 > worst:
                worst, idx = d2, i
        if worst > tol2:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [c for c, k in zip(coords, keep) if k]


def offset_point(origin: LonLat, dest: LonLat, frac: float, offset_mi: float) -> LonLat:
    """Point at `frac` along the origin→dest line, pushed sideways by offset_mi.

    Used to build detour waypoints for alternative routes on long trips.
    """
    lon = origin[0] + (dest[0] - origin[0]) * frac
    lat = origin[1] + (dest[1] - origin[1]) * frac
    dx = (dest[0] - origin[0]) * math.cos(math.radians(lat))
    dy = dest[1] - origin[1]
    norm = math.hypot(dx, dy) or 1.0
    # Unit perpendicular in (east, north) miles-ish space.
    px, py = -dy / norm, dx / norm
    deg_lat = offset_mi / 69.0
    deg_lon = offset_mi / (69.0 * max(math.cos(math.radians(lat)), 0.1))
    return (lon + px * deg_lon, lat + py * deg_lat)
