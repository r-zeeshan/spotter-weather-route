import pytest

from routing.services.geo import cumulative_miles, sample_route, vertex_times
from routing.services.recommend import rank, score_route
from routing.services.risk import Conditions, Risk, assess, classify_rain, classify_snow, classify_wind

L, M, H, S, N = Risk.LOW, Risk.MODERATE, Risk.HIGH, Risk.SEVERE, Risk.NO_TRAVEL


@pytest.mark.parametrize(
    "mph,expected",
    [(0, L), (24.9, L), (25, M), (34.9, M), (35, H), (44.9, H), (45, S), (54.9, S), (55, N), (80, N)],
)
def test_wind_bands(mph, expected):
    assert classify_wind(mph) == expected


@pytest.mark.parametrize(
    "inch,expected",
    [(0, L), (0.099, L), (0.10, M), (0.249, M), (0.25, H), (0.49, H), (0.50, S), (1.00, S), (1.01, N)],
)
def test_rain_bands(inch, expected):
    assert classify_rain(inch) == expected


@pytest.mark.parametrize(
    "inch,expected",
    [(0.49, L), (0.5, M), (0.99, M), (1.0, H), (1.99, H), (2.0, S), (3.0, S), (3.01, N)],
)
def test_snow_bands(inch, expected):
    assert classify_snow(inch) == expected


@pytest.mark.parametrize(
    "wind,load,expected",
    [
        (55, 0, N),  # >=55 is No Travel for any load
        (50, 30_000, S),  # 45-54 at exactly 30k: rule needs >30k
        (50, 30_001, N),  # 45-54 and >30k → No Travel
        (40, 40_000, H),  # 35-44 at exactly 40k stays High
        (40, 40_001, S),  # 35-44 and >40k → Severe
        (40, 35_000, H),  # 35-44 between 30k and 40k: no rule applies
        (30, 80_000, M),  # load rules don't touch moderate wind
    ],
)
def test_load_rules(wind, load, expected):
    assert assess(Conditions(wind, 0, 0), load).risk == expected


def test_overall_is_worst_factor():
    a = assess(Conditions(wind_mph=10, rain_in_hr=0.3, snow_in_hr=2.5), 20_000)
    assert a.risk == S and a.driver == "snow"
    assert assess(Conditions(5, 0, 0), 20_000).driver == "none"


def _line(miles: float, n: int = 101):
    # Straight line along the equator: 1 degree lon ≈ 69.09 mi.
    deg = miles / 69.09
    return [(deg * i / (n - 1), 0.0) for i in range(n)]


def test_sampling_spacing_and_segments_sum_to_length():
    coords = _line(260)
    cum = cumulative_miles(coords)
    times = vertex_times(coords, cum, [], 4 * 3600)
    samples = sample_route(coords, times, 25)
    miles = [s.mile for s in samples]
    assert miles[0] == 0 and miles[1] == 25 and miles[-1] == pytest.approx(cum[-1])
    assert len(samples) == 12  # 0,25,...,250, then destination
    assert sum(s.segment_mi for s in samples) == pytest.approx(cum[-1])
    assert samples[-1].segment_mi == 0


def test_eta_uses_step_durations_not_average_speed():
    coords = _line(100, n=3)  # two 50-mile halves
    cum = cumulative_miles(coords)
    # First half slow (2h), second half fast (0.5h).
    steps = [{"way_points": [0, 1], "duration": 7200}, {"way_points": [1, 2], "duration": 1800}]
    times = vertex_times(coords, cum, steps, 9000)
    samples = sample_route(coords, times, 25)
    by_mile = {round(s.mile): s.seconds for s in samples}
    assert by_mile[25] == pytest.approx(3600, rel=0.01)  # halfway through the slow step
    assert by_mile[75] == pytest.approx(7200 + 900, rel=0.01)


def test_recommendation_order():
    safe_slow = score_route([(100, L)], duration_s=5 * 3600)
    severe_fast = score_route([(90, L), (10, S)], duration_s=3 * 3600)
    high_fast = score_route([(80, L), (20, H)], duration_s=3 * 3600)
    assert rank([severe_fast, high_fast, safe_slow]) == [2, 1, 0]


def test_tiebreak_on_average_then_time():
    a = score_route([(100, M)], 4 * 3600)
    b = score_route([(100, L)], 5 * 3600)
    c = score_route([(100, L)], 4 * 3600)
    assert rank([a, b, c]) == [2, 1, 0]


def test_no_travel_counts_as_severe_and_ranks_worst():
    nt = score_route([(95, L), (5, N)], 3600)
    sv = score_route([(90, L), (10, S)], 3600)
    assert nt.severe_mi == 5
    assert rank([nt, sv]) == [1, 0]


def test_explanation_names_decider_per_route():
    from routing.services.recommend import explain

    best = score_route([(100, L)], 5 * 3600)
    riskier = score_route([(90, L), (10, M)], 3 * 3600)
    slower = score_route([(100, L)], 6 * 3600)
    text = explain(best, [("Route A", riskier), ("Route C", slower)])
    assert "vs Route A: lower average risk" in text
    assert "vs Route C: faster at equal risk (60 min quicker)" in text


def test_simplify_keeps_shape_endpoints():
    from routing.services.geo import simplify

    straight = [(i * 0.01, 0.0) for i in range(100)]
    assert simplify(straight, 0.001) == [straight[0], straight[-1]]
    corner = [(0, 0), (1, 0.0001), (2, 0), (2, 1)]
    assert simplify(corner, 0.001) == [(0, 0), (2, 0), (2, 1)]


def test_throttle_uses_real_ip_header():
    from rest_framework.test import APIRequestFactory

    from routing.throttling import ClientIPThrottle

    f = APIRequestFactory()
    t = ClientIPThrottle()
    assert t.get_ident(f.get("/", HTTP_X_REAL_IP="9.9.9.9", HTTP_X_FORWARDED_FOR="9.9.9.9, 10.0.0.7")) == "9.9.9.9"
    assert t.get_ident(f.get("/", REMOTE_ADDR="127.0.0.1")) == "127.0.0.1"


def test_detour_that_rides_existing_route_counts_as_shared():
    from routing.services.ors import RawRoute, _cells, _shared_fraction

    main = RawRoute(coords=[(-100 + i * 0.01, 40.0) for i in range(500)], distance_mi=0, duration_s=0, steps=[], via="detour")
    wiggle = RawRoute(coords=main.coords[:200] + [(-98, 40.3)] + main.coords[200:], distance_mi=0, duration_s=0, steps=[], via="detour")
    other = RawRoute(coords=[(-100 + i * 0.01, 41.0) for i in range(500)], distance_mi=0, duration_s=0, steps=[], via="detour")
    assert _shared_fraction(wiggle, _cells(main, 0.04), 0.04) > 0.8
    assert _shared_fraction(other, _cells(main, 0.04), 0.04) == 0


def test_storm_peaks_at_centre_and_leaves_far_points_alone():
    from routing.services import storm

    calm = {"wind": [5.0] * 24, "gust": [8.0] * 24, "rain": [0.0] * 24, "snow": [0.0] * 24, "temp_f": [50.0] * 24}
    near, far = storm.inject([(40.0, -100.0), (45.0, -80.0)], [calm, calm], (40.0, -100.0), peak_h=10)
    assert near["wind"][10] >= 55 and near["rain"][10] > 1.0  # No Travel at the core
    assert far == calm
    assert calm["wind"][10] == 5.0  # cached input not mutated


def test_load_escalation_is_flagged_only_when_the_load_changed_the_level():
    assert assess(Conditions(37, 0, 0), 45_000).load_escalated
    assert not assess(Conditions(37, 0, 0), 35_000).load_escalated
    assert not assess(Conditions(60, 0, 0), 45_000).load_escalated  # No Travel for any load


def test_long_trips_stay_within_the_weather_lookup_budget():
    from routing.services.weather import MAX_LOOKUPS, snap_points

    coast_to_coast = [(34 + r * 2 + i * 0.02, -118 + i * 0.157) for r in range(3) for i in range(280)]
    assert len(set(snap_points(coast_to_coast))) <= MAX_LOOKUPS
    assert snap_points([(39.74, -104.99)]) == [(39.7, -105.0)]  # short trips keep the fine grid


@pytest.mark.parametrize("path", ["geocode", "plan"])
def test_upstream_timeout_is_a_clean_502(client, settings, path):
    from unittest.mock import patch

    import requests

    settings.ORS_API_KEY = "test"
    settings.SECURE_SSL_REDIRECT = False
    body = {"origin": {"lat": 40, "lon": -100}, "destination": {"lat": 41, "lon": -90}, "departure": "2026-12-22T00:00Z", "load_lbs": 1}
    with patch("requests.request", side_effect=requests.ReadTimeout):
        if path == "geocode":
            r = client.get("/api/geocode/?q=timeout-case")
        else:
            r = client.post("/api/plan/", body, content_type="application/json")
    assert r.status_code == 502 and "not responding" in r.json()["detail"]
