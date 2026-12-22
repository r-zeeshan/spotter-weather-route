"""Weather risk classification, straight from the assessment's rule table.

Levels are ordered integers so "worst of" is just max().
Band edges: the brief's ranges overlap at their boundaries (e.g. rain
"0.10-0.25" and "0.25-0.50"). We resolve each shared edge upward into the
more severe band, except where the brief states a strict ">" for No Travel
(rain > 1.00, snow > 3.0), so 1.00 in/hr rain is Severe, not No Travel.
"""

from dataclasses import dataclass
from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


def classify_wind(mph: float) -> Risk:
    if mph >= 55:
        return Risk.NO_TRAVEL
    if mph >= 45:
        return Risk.SEVERE
    if mph >= 35:
        return Risk.HIGH
    if mph >= 25:
        return Risk.MODERATE
    return Risk.LOW


def classify_rain(in_per_hr: float) -> Risk:
    if in_per_hr > 1.00:
        return Risk.NO_TRAVEL
    if in_per_hr >= 0.50:
        return Risk.SEVERE
    if in_per_hr >= 0.25:
        return Risk.HIGH
    if in_per_hr >= 0.10:
        return Risk.MODERATE
    return Risk.LOW


def classify_snow(in_per_hr: float) -> Risk:
    if in_per_hr > 3.0:
        return Risk.NO_TRAVEL
    if in_per_hr >= 2.0:
        return Risk.SEVERE
    if in_per_hr >= 1.0:
        return Risk.HIGH
    if in_per_hr >= 0.5:
        return Risk.MODERATE
    return Risk.LOW


def apply_load_rules(wind_mph: float, load_lbs: float, wind_risk: Risk) -> Risk:
    """Heavier trucks are escalated in high wind. Never lowers the risk."""
    if wind_mph >= 55:
        return Risk.NO_TRAVEL
    if wind_mph >= 45 and load_lbs > 30_000:
        return Risk.NO_TRAVEL
    if wind_mph >= 35 and load_lbs > 40_000:
        return max(wind_risk, Risk.SEVERE)
    return wind_risk


@dataclass(frozen=True)
class Conditions:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class Assessment:
    risk: Risk
    wind: Risk
    rain: Risk
    snow: Risk
    driver: str  # which factor set the overall level
    load_escalated: bool  # the load rules raised the wind level

    def as_dict(self) -> dict:
        return {
            "level": int(self.risk),
            "label": self.risk.label,
            "wind": int(self.wind),
            "rain": int(self.rain),
            "snow": int(self.snow),
            "driver": self.driver,
            "load_escalated": self.load_escalated,
        }


def assess(c: Conditions, load_lbs: float) -> Assessment:
    base_wind = classify_wind(c.wind_mph)
    wind = apply_load_rules(c.wind_mph, load_lbs, base_wind)
    rain = classify_rain(c.rain_in_hr)
    snow = classify_snow(c.snow_in_hr)
    overall = max(wind, rain, snow)
    if overall == Risk.LOW:
        driver = "none"
    else:
        driver = max((("wind", wind), ("snow", snow), ("rain", rain)), key=lambda p: p[1])[0]
    return Assessment(overall, wind, rain, snow, driver, load_escalated=wind > base_wind)
