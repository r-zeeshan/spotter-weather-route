"""Synthetic storm for demos and review.

Real weather is often calm, which hides the risk logic. In "storm" mode a
moving storm cell is laid over the real forecast, centred where the
fastest route's truck will be about 45% into its trip, so the
recommendation, load rules and heatmap all have something to react to.
Every value still flows through the same risk rules; only the inputs change.
"""

import math

from .geo import haversine_mi

RADIUS_MI = 60  # gaussian sigma in space
SPAN_H = 6  # gaussian sigma in time
DRIFT_MPH = 25  # storm moves east-northeast
PEAK_WIND = 62  # added mph at the core: No Travel for any load
PEAK_PRECIP = 1.2  # in/hr at the core (rain, or snow when below freezing x2.5)


def inject(points: list[tuple[float, float]], series: list[dict], center: tuple[float, float], peak_h: float) -> list[dict]:
    """Return storm-adjusted copies of `series` for each (lat, lon) in `points`."""
    clat, clon = center
    out = []
    for (lat, lon), wx in zip(points, series):
        s = {k: list(v) for k, v in wx.items()}
        for h in range(len(s["wind"])):
            dt = h - peak_h
            if abs(dt) > 3 * SPAN_H:
                continue
            # Storm centre drifts east-northeast over time.
            moved = DRIFT_MPH * dt
            c_lat = clat + moved * 0.35 / 69.0
            c_lon = clon + moved * 0.94 / (69.0 * max(math.cos(math.radians(clat)), 0.1))
            d = haversine_mi((lon, lat), (c_lon, c_lat))
            f = math.exp(-(d * d) / (2 * RADIUS_MI**2) - (dt * dt) / (2 * SPAN_H**2))
            if f < 0.02:
                continue
            s["wind"][h] += PEAK_WIND * f
            s["gust"][h] += PEAK_WIND * 1.3 * f
            if s["temp_f"][h] <= 32:
                s["snow"][h] += PEAK_PRECIP * 2.5 * f
            else:
                s["rain"][h] += PEAK_PRECIP * f
        out.append(s)
    return out
