"""Route scoring and the recommendation order from the brief.

1. Fewest Severe miles   2. Fewest High miles
3. Lowest average risk   4. Shortest travel time

No Travel isn't in the brief's list, but a No Travel mile is strictly worse
than a Severe one, so it is compared first. Severe miles are compared
including No Travel miles ("at least Severe"), so a route can't look better
on the Severe criterion just because its worst stretch is No Travel.
"""

from dataclasses import dataclass

from .risk import Risk


@dataclass(frozen=True)
class RouteScore:
    no_travel_mi: float
    severe_mi: float  # miles at Severe or worse
    high_mi: float  # miles at exactly High
    avg_risk: float  # distance-weighted mean level, 0..4
    duration_s: float

    def key(self) -> tuple:
        # Round so float noise (e.g. 0.0000001 mi) can't flip a tie.
        return (
            round(self.no_travel_mi, 1),
            round(self.severe_mi, 1),
            round(self.high_mi, 1),
            round(self.avg_risk, 3),
            self.duration_s,
        )

    def as_dict(self) -> dict:
        return {
            "no_travel_miles": round(self.no_travel_mi, 1),
            "severe_miles": round(self.severe_mi, 1),
            "high_miles": round(self.high_mi, 1),
            "avg_risk": round(self.avg_risk, 2),
        }


def score_route(segments: list[tuple[float, Risk]], duration_s: float) -> RouteScore:
    """segments: (miles, risk) for each checkpoint's stretch of road."""
    total = sum(mi for mi, _ in segments)
    no_travel = sum(mi for mi, r in segments if r >= Risk.NO_TRAVEL)
    severe = sum(mi for mi, r in segments if r >= Risk.SEVERE)
    high = sum(mi for mi, r in segments if r == Risk.HIGH)
    avg = sum(mi * int(r) for mi, r in segments) / total if total > 0 else 0.0
    return RouteScore(no_travel, severe, high, avg, duration_s)


def rank(scores: list[RouteScore]) -> list[int]:
    """Indices of routes, best first."""
    return sorted(range(len(scores)), key=lambda i: scores[i].key())


def _decider(best: RouteScore, other: RouteScore) -> str:
    b, o = best.key(), other.key()
    if b[0] != o[0]:
        return f"avoids No Travel conditions ({b[0]:g} vs {o[0]:g} mi)"
    if b[1] != o[1]:
        return f"fewer Severe miles ({b[1]:g} vs {o[1]:g})"
    if b[2] != o[2]:
        return f"fewer High-risk miles ({b[2]:g} vs {o[2]:g})"
    if b[3] != o[3]:
        digits = 2 if round(b[3], 2) != round(o[3], 2) else 3
        return f"lower average risk ({b[3]:.{digits}f} vs {o[3]:.{digits}f})"
    if b[4] != o[4]:
        return f"faster at equal risk ({(o[4] - b[4]) / 60:.0f} min quicker)"
    return "tied on every criterion"


def explain(best: RouteScore, others: list[tuple[str, RouteScore]]) -> str:
    """Why the winner beats each other route: the first criterion that differs."""
    if not others:
        return "Only one route was available."
    parts = [f"vs {name}: {_decider(best, sc)}" for name, sc in others]
    return "Recommended — " + "; ".join(parts) + "."
