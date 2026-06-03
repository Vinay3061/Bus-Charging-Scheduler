"""Generate all valid charging plans for a bus.

A valid plan is a subset of stations (in route order) such that
no segment between consecutive charges — or between origin/destination
and the nearest charge — exceeds the battery range.
"""

from itertools import combinations
from typing import List

from .models import Bus, Route, BusDefaults


def generate_valid_plans(
    bus: Bus, route: Route, defaults: BusDefaults
) -> List[List[str]]:
    """Enumerate every valid charging plan for the given bus.

    Returns a list of plans, where each plan is a list of station IDs
    in travel order.  Plans are sorted shortest-first.
    """
    stations = route.get_charging_stations_for_direction(bus.direction)
    cum_dist = route.get_cumulative_distances(bus.direction)
    stops = route.get_ordered_stops(bus.direction)
    origin = stops[0]
    destination = stops[-1]

    valid: List[List[str]] = []

    for r in range(len(stations) + 1):
        for combo in combinations(stations, r):
            plan = list(combo)  # already in route order
            if _is_valid(plan, origin, destination, cum_dist, defaults.battery_range_km):
                valid.append(plan)

    # Sort: fewer stops first (preferred), then by station order
    valid.sort(key=lambda p: (len(p), p))
    return valid


def _is_valid(
    plan: List[str],
    origin: str,
    destination: str,
    cum_dist: dict,
    battery_range: float,
) -> bool:
    """Check that every leg in the plan is within battery range."""
    waypoints = [origin] + plan + [destination]
    for i in range(len(waypoints) - 1):
        leg = cum_dist[waypoints[i + 1]] - cum_dist[waypoints[i]]
        if leg > battery_range:
            return False
    return True
