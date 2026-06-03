"""Scheduler engine — the single entry point for scheduling.

Usage:
    from scheduler.engine import SchedulerEngine
    from scheduler.loader import load_scenario

    scenario = load_scenario("scenarios/scenario_1.json")
    engine = SchedulerEngine()
    result = engine.schedule(scenario)
"""

from typing import Dict, List, Optional

from .models import Scenario, ScheduleResult
from .plan_generator import generate_valid_plans
from .rules import ScoringRule, get_default_rules
from .simulator import Simulator


class SchedulerEngine:
    """Orchestrates plan assignment and simulation.

    Args:
        rules: scoring rules to use.  Defaults to all registered rules.
    """

    def __init__(self, rules: Optional[List[ScoringRule]] = None):
        self.rules = rules if rules is not None else get_default_rules()

    def schedule(self, scenario: Scenario) -> ScheduleResult:
        """Run the full scheduling pipeline for a scenario.

        1. Generate valid charging plans for every bus.
        2. Assign the best plan to each bus (greedy, by departure order).
        3. Simulate all buses with event-driven conflict resolution.
        """
        assignments = self._assign_plans(scenario)
        simulator = Simulator(scenario, self.rules)
        return simulator.simulate(assignments)

    # ------------------------------------------------------------------

    def _assign_plans(self, scenario: Scenario) -> Dict[str, List[str]]:
        """Greedily assign charging plans, processing buses by departure time."""
        route = scenario.route
        defaults = scenario.bus_defaults
        weights = scenario.weights

        station_loads: Dict[str, int] = {s.id: 0 for s in route.stations}
        assignments: Dict[str, List[str]] = {}

        for bus in sorted(scenario.buses, key=lambda b: b.departure_minutes):
            plans = generate_valid_plans(bus, route, defaults)

            if not plans:
                raise ValueError(
                    f"No valid charging plan for bus {bus.id}. "
                    f"Check route distances vs. battery range."
                )

            best_plan = min(plans, key=lambda p: self._plan_cost(p, bus.id, weights, station_loads))
            assignments[bus.id] = best_plan

            for sid in best_plan:
                station_loads[sid] += 1

        return assignments

    def _plan_cost(self, plan, bus_id, weights, station_loads) -> float:
        """Weighted sum of all rule plan scores."""
        ctx = {"station_loads": station_loads, "num_stops": len(plan)}
        return sum(
            getattr(weights, rule.name, 0) * rule.plan_score(plan, bus_id, ctx)
            for rule in self.rules
        )
