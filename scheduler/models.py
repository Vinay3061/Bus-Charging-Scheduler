"""Data models for the bus charging scheduler.

All types are plain dataclasses — no business logic.
Input types describe the scenario; output types describe the schedule.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional


# ---------------------------------------------------------------------------
# Input types — describe the world
# ---------------------------------------------------------------------------

@dataclass
class Station:
    """A charging station along the route."""
    id: str
    chargers: int = 1


@dataclass
class Segment:
    """A segment of the route between two consecutive stops."""
    from_stop: str
    to_stop: str
    distance_km: float


@dataclass
class Route:
    """The full route definition with endpoints, stations, and segments."""
    name: str
    endpoints: List[str]
    stations: List[Station]
    segments: List[Segment]

    # --- derived helpers (computed from the data, not business logic) ---

    def get_ordered_stops(self, direction: str) -> List[str]:
        """Get all stops (endpoints + stations) in travel order.

        Args:
            direction: e.g. "Bengaluru->Kochi" or "Kochi->Bengaluru"
        """
        forward = [self.segments[0].from_stop]
        for seg in self.segments:
            forward.append(seg.to_stop)

        start = direction.split("->")[0].strip()
        if forward[0] == start:
            return list(forward)
        return list(reversed(forward))

    def get_cumulative_distances(self, direction: str) -> Dict[str, float]:
        """Return {stop: cumulative_km_from_origin} for the given direction."""
        stops = self.get_ordered_stops(direction)

        # Build adjacency distance map (works both directions)
        adj: Dict[tuple, float] = {}
        for seg in self.segments:
            adj[(seg.from_stop, seg.to_stop)] = seg.distance_km
            adj[(seg.to_stop, seg.from_stop)] = seg.distance_km

        result = {stops[0]: 0.0}
        for i in range(1, len(stops)):
            result[stops[i]] = result[stops[i - 1]] + adj[(stops[i - 1], stops[i])]
        return result

    def get_charging_stations_for_direction(self, direction: str) -> List[str]:
        """Return station IDs in travel order for the given direction."""
        stops = self.get_ordered_stops(direction)
        station_ids = {s.id for s in self.stations}
        return [s for s in stops if s in station_ids]

    def get_station_ids(self) -> List[str]:
        """Return station IDs in forward route order."""
        return [s.id for s in self.stations]

    @property
    def total_distance(self) -> float:
        return sum(s.distance_km for s in self.segments)


@dataclass
class BusDefaults:
    """Default physical parameters for all buses."""
    battery_range_km: float = 240.0
    charging_time_min: float = 25.0
    speed_kmh: float = 60.0


@dataclass
class Weights:
    """Tunable weights for the three scheduling objectives."""
    individual: float = 1.0
    operator: float = 1.0
    overall: float = 1.0


@dataclass
class Bus:
    """A bus in the scenario."""
    id: str
    operator: str
    direction: str    # e.g. "Bengaluru->Kochi"
    departure: str    # "HH:MM"

    @property
    def departure_minutes(self) -> float:
        """Convert departure time to minutes from midnight."""
        h, m = map(int, self.departure.split(":"))
        return h * 60 + m


@dataclass
class Scenario:
    """A complete scenario — everything the scheduler needs."""
    name: str
    description: str
    route: Route
    bus_defaults: BusDefaults
    weights: Weights
    operators: List[str]
    buses: List[Bus]


# ---------------------------------------------------------------------------
# Output types — describe the schedule
# ---------------------------------------------------------------------------

@dataclass
class ChargingEvent:
    """One charging stop in a bus's journey."""
    station_id: str
    arrival_time: float         # minutes from midnight
    wait_time: float            # minutes waiting for charger
    charge_start: float         # minutes from midnight
    charge_end: float           # minutes from midnight
    remaining_range_km: float   # range left when arriving at station


@dataclass
class BusTimeline:
    """Complete timeline for a single bus's journey."""
    bus: Bus
    charging_plan: List[str]          # station IDs in visit order
    charging_events: List[ChargingEvent]
    departure_time: float             # minutes from midnight
    arrival_time: float               # minutes from midnight
    total_wait_time: float            # sum of all waits at chargers
    total_travel_time: float          # arrival - departure (including waits + charges)


@dataclass
class StationLogEntry:
    """One bus's visit to a charging station."""
    bus_id: str
    operator: str
    direction: str
    arrival_time: float
    wait_time: float
    charge_start: float
    charge_end: float


@dataclass
class StationLog:
    """Log of all charging events at a station, in charge order."""
    station_id: str
    entries: List[StationLogEntry]


@dataclass
class ScheduleResult:
    """Complete output of the scheduler."""
    scenario: Scenario
    bus_timelines: List[BusTimeline]
    station_logs: Dict[str, StationLog]
