"""Builds the full trip plan: routes → checkpoints → weather at ETA → risk → ranking,
plus the corridor heatmap grid for the 0–48 h slider.

All weather (every checkpoint on every route, and every heatmap cell) is
fetched in one batched pass over a single hourly window starting at the
departure hour, so a plan costs a handful of HTTP calls regardless of size.
"""

import math
from datetime import datetime, timedelta

from .geo import Sample, cumulative_miles, sample_route, simplify, vertex_times
from .ors import RawRoute, get_routes
from .recommend import explain, rank, score_route
from .risk import Conditions, assess
from . import storm
from .weather import floor_hour, hourly_series

HEATMAP_HOURS = 49  # 0..48 inclusive
GRID_DEG = 0.5  # heatmap cell snap (~35 mi): forecast models are coarser than this matters
MAX_HEAT_POINTS = 150
ROUTE_NAMES = ["Route A", "Route B", "Route C"]


def _hour_index(start: datetime, departure: datetime, seconds: float) -> int:
    eta = departure + timedelta(seconds=seconds)
    return max(0, round((eta - start).total_seconds() / 3600))


def _corridor_points(routes: list[RawRoute]) -> list[tuple[float, float]]:
    """Grid cells covering each route plus ~40 miles to either side."""
    longest = max(r.distance_mi for r in routes)
    step = max(20.0, longest / 50)
    cells: dict[tuple[int, int], tuple[float, float]] = {}

    for r in routes:
        cum = cumulative_miles(r.coords)
        k, d = 0, 0.0
        while d <= cum[-1]:
            while k < len(cum) - 2 and cum[k + 1] < d:
                k += 1
            a, b = r.coords[k], r.coords[min(k + 1, len(r.coords) - 1)]
            lat = a[1]
            # Local direction → unit normal (in degree space, lon scaled by cos lat).
            dx = (b[0] - a[0]) * math.cos(math.radians(lat))
            dy = b[1] - a[1]
            n = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / n, dx / n
            for off in (-40, 0, 40):
                plat = a[1] + ny * off / 69.0
                plon = a[0] + nx * off / (69.0 * max(math.cos(math.radians(lat)), 0.1))
                key = (round(plat / GRID_DEG), round(plon / GRID_DEG))
                cells.setdefault(key, (key[0] * GRID_DEG, key[1] * GRID_DEG))
            d += step

    pts = list(cells.values())
    if len(pts) > MAX_HEAT_POINTS:
        stride = len(pts) / MAX_HEAT_POINTS
        pts = [pts[int(i * stride)] for i in range(MAX_HEAT_POINTS)]
    return pts  # (lat, lon)


def build_plan(
    origin: dict, dest: dict, departure: datetime, load_lbs: float, interval_mi: float, scenario: str = "live"
) -> dict:
    o, d = (origin["lon"], origin["lat"]), (dest["lon"], dest["lat"])
    raw = get_routes(o, d, load_lbs)

    per_route: list[tuple[RawRoute, list[Sample]]] = []
    for r in raw:
        times = vertex_times(r.coords, cumulative_miles(r.coords), r.steps, r.duration_s)
        per_route.append((r, sample_route(r.coords, times, interval_mi)))

    start = floor_hour(departure)
    longest_h = math.ceil(max(r.duration_s for r in raw) / 3600) + 2
    hours = max(HEATMAP_HOURS, longest_h + 1)

    heat_pts = _corridor_points(raw)
    cp_pts = [(s.lat, s.lon) for _, samples in per_route for s in samples]
    series = hourly_series(cp_pts + heat_pts, start, hours)
    if scenario == "storm":
        # Centre the storm on the fastest route, 45% of the way in time.
        r0, samples0 = per_route[0]
        at = samples0[min(range(len(samples0)), key=lambda k: abs(samples0[k].seconds - 0.45 * r0.duration_s))]
        peak_h = (departure - start).total_seconds() / 3600 + at.seconds / 3600
        series = storm.inject(cp_pts + heat_pts, series, (at.lat, at.lon), peak_h)
    cp_series, heat_series = series[: len(cp_pts)], series[len(cp_pts) :]

    routes_out, scores, i = [], [], 0
    for n, (r, samples) in enumerate(per_route):
        checkpoints, segs = [], []
        for s in samples:
            wx = cp_series[i]
            i += 1
            h = min(_hour_index(start, departure, s.seconds), hours - 1)
            cond = Conditions(wx["wind"][h], wx["rain"][h], wx["snow"][h])
            a = assess(cond, load_lbs)
            segs.append((s.segment_mi, a.risk))
            checkpoints.append(
                {
                    "lon": round(s.lon, 5),
                    "lat": round(s.lat, 5),
                    "mile": round(s.mile, 1),
                    "eta": (departure + timedelta(seconds=s.seconds)).isoformat(),
                    "hours_from_departure": round(s.seconds / 3600, 2),
                    "weather": {
                        "wind_mph": round(cond.wind_mph, 1),
                        "gust_mph": round(wx["gust"][h], 1),
                        "rain_in_hr": round(cond.rain_in_hr, 3),
                        "snow_in_hr": round(cond.snow_in_hr, 3),
                        "temp_f": round(wx["temp_f"][h], 1),
                    },
                    "risk": a.as_dict(),
                }
            )
        score = score_route(segs, r.duration_s)
        scores.append(score)
        routes_out.append(
            {
                "id": n,
                "name": ROUTE_NAMES[n],
                "source": r.via,
                "distance_miles": round(r.distance_mi, 1),
                "duration_s": round(r.duration_s),
                "arrival": (departure + timedelta(seconds=r.duration_s)).isoformat(),
                "geometry": [[round(x, 5), round(y, 5)] for x, y in simplify(r.coords, 0.0003)],
                "checkpoints": checkpoints,
                "summary": score.as_dict(),
                "worst": max((c["risk"]["level"] for c in checkpoints), default=0),
            }
        )

    order = rank(scores)
    best = order[0]
    for pos, idx in enumerate(order):
        routes_out[idx]["rank"] = pos + 1

    heat = []
    for (lat, lon), wx in zip(heat_pts, heat_series):
        levels = [
            int(assess(Conditions(wx["wind"][h], wx["rain"][h], wx["snow"][h]), load_lbs).risk)
            for h in range(HEATMAP_HOURS)
        ]
        heat.append({"lat": lat, "lon": lon, "risk": levels})

    return {
        "origin": origin,
        "destination": dest,
        "departure": departure.isoformat(),
        "forecast_start": start.isoformat(),
        "load_lbs": load_lbs,
        "scenario": scenario,
        "interval_miles": interval_mi,
        "routes": routes_out,
        "recommended": best,
        "reason": explain(scores[best], [(routes_out[i]["name"], scores[i]) for i in order[1:]]),
        "heatmap": {"hours": HEATMAP_HOURS, "points": heat},
    }

