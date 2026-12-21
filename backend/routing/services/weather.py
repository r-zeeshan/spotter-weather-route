"""Open-Meteo hourly forecast client (free, no key).

Units are requested as mph and inches so values plug straight into the
risk table. Open-Meteo's hourly rain/showers/snowfall are totals for the
preceding hour, i.e. in/hr. Rain intensity = rain + showers (convective
rain is reported separately and would otherwise be missed).

Many locations go into one request (comma-separated lat/lon), chunked so
the URL stays reasonable. Responses are cached per rounded point and day.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests
from django.core.cache import cache

URL = "https://api.open-meteo.com/v1/forecast"
CHUNK = 50
TIMEOUT = 12  # per attempt; a stalled request is retried once rather than waited on
WORKERS = 4
SNAP = 0.1  # degrees (~7 mi)
HOURLY = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,temperature_2m"
MAX_FORECAST_DAYS = 15


class WeatherError(Exception):
    pass


def floor_hour(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _key(lat: float, lon: float, start: datetime, hours: int) -> str:
    return f"wx:{lat:.2f}:{lon:.2f}:{start:%Y%m%d%H}:{hours}"


def hourly_series(points: list[tuple[float, float]], start: datetime, hours: int) -> list[dict]:
    """Hourly forecast for each (lat, lon), `hours` long from `start` (UTC hour).

    Returns, per point: {"wind": [...], "gust": [...], "rain": [...],
    "snow": [...], "temp_f": [...]}, each `hours` long.
    """
    # Forecast models resolve ~3-11 km, so points closer than SNAP degrees
    # share one lookup. Overlapping routes then cost almost nothing extra.
    snapped = [(round(lat / SNAP) * SNAP, round(lon / SNAP) * SNAP) for lat, lon in points]
    unique = list(dict.fromkeys(snapped))
    if len(unique) < len(points):
        by_key = dict(zip(unique, hourly_series_exact(unique, start, hours)))
        return [by_key[p] for p in snapped]
    return hourly_series_exact(points, start, hours)


def hourly_series_exact(points: list[tuple[float, float]], start: datetime, hours: int) -> list[dict]:
    start = floor_hour(start)
    now = floor_hour(datetime.now(timezone.utc))
    if start + timedelta(hours=hours) > now + timedelta(days=MAX_FORECAST_DAYS):
        raise WeatherError("Trip runs past the ~15-day forecast horizon; pick an earlier departure.")
    if start < now - timedelta(days=60):
        raise WeatherError("Departure is too far in the past for forecast data.")

    out: list[dict | None] = [cache.get(_key(lat, lon, start, hours)) for lat, lon in points]
    missing = [i for i, v in enumerate(out) if v is None]
    end = start + timedelta(hours=hours - 1)

    def fetch(idx: list[int]) -> list[dict]:
        params = {
            "latitude": ",".join(f"{points[i][0]:.3f}" for i in idx),
            "longitude": ",".join(f"{points[i][1]:.3f}" for i in idx),
            "hourly": HOURLY,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timezone": "GMT",
            "start_hour": start.strftime("%Y-%m-%dT%H:%M"),
            "end_hour": end.strftime("%Y-%m-%dT%H:%M"),
        }
        last: Exception | None = None
        for attempt in range(2):  # one retry: Open-Meteo occasionally stalls
            try:
                resp = requests.get(URL, params=params, timeout=TIMEOUT)
                if resp.status_code == 200:
                    data = resp.json()
                    return data if isinstance(data, list) else [data]
                last = WeatherError(f"Weather request failed ({resp.status_code}): {resp.text[:200]}")
                if resp.status_code < 500 and resp.status_code != 429:
                    break
            except requests.RequestException as e:
                last = WeatherError(f"Weather service unreachable: {e}")
            time.sleep(1 + attempt)
        raise last  # type: ignore[misc]

    chunks = [missing[c : c + CHUNK] for c in range(0, len(missing), CHUNK)]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(fetch, chunks))

    for idx, data in zip(chunks, results):
        for i, loc in zip(idx, data):
            h = loc["hourly"]
            series = {
                "wind": _clean(h["wind_speed_10m"]),
                "gust": _clean(h["wind_gusts_10m"]),
                "rain": [a + b for a, b in zip(_clean(h["rain"]), _clean(h["showers"]))],
                "snow": _clean(h["snowfall"]),
                "temp_f": _clean(h["temperature_2m"]),
            }
            out[i] = series
            lat, lon = points[i]
            cache.set(_key(lat, lon, start, hours), series, 60 * 30)
    return out  # type: ignore[return-value]


def _clean(values: list) -> list[float]:
    return [float(v) if v is not None else 0.0 for v in values]
