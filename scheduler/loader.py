"""Load scenarios from JSON files.

Each JSON file is self-contained: route, stations, bus defaults, weights,
operators, and bus list — everything the scheduler needs.
"""

import json
import os
from typing import List

from .models import (
    Bus,
    BusDefaults,
    Route,
    Scenario,
    Segment,
    Station,
    Weights,
)


def load_scenario(path: str) -> Scenario:
    """Parse a scenario JSON file into a ``Scenario`` dataclass."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    route_data = data["route"]

    route = Route(
        name=route_data["name"],
        endpoints=route_data["endpoints"],
        stations=[Station(**s) for s in route_data["stations"]],
        segments=[
            Segment(
                from_stop=seg["from"],
                to_stop=seg["to"],
                distance_km=seg["distance_km"],
            )
            for seg in route_data["segments"]
        ],
    )

    bus_defaults = BusDefaults(**data.get("bus_defaults", {}))
    weights = Weights(**data.get("weights", {}))
    buses = [Bus(**b) for b in data["buses"]]

    return Scenario(
        name=data["name"],
        description=data.get("description", ""),
        route=route,
        bus_defaults=bus_defaults,
        weights=weights,
        operators=data.get("operators", []),
        buses=buses,
    )


def list_scenarios(directory: str) -> List[str]:
    """Return sorted list of absolute paths to scenario JSON files."""
    paths = []
    for fname in sorted(os.listdir(directory)):
        if fname.endswith(".json"):
            paths.append(os.path.join(directory, fname))
    return paths
