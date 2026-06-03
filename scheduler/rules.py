"""Pluggable scoring rules for the scheduler.

Each rule influences two decisions:
  1. Plan selection  — which charging plan to assign to a bus.
  2. Queue priority  — which bus charges first at a contested station.

Rules are registered by name.  The engine looks up weights from the
scenario's ``weights`` object using ``getattr(weights, rule.name)``,
so adding a new weight is just adding a field to ``Weights`` and a
matching key in the scenario JSON.

To add a new rule:
    1. Subclass ``ScoringRule``
    2. Call ``register_rule("my_rule", MyRuleClass)``
    3. Add ``"my_rule": <weight>`` to the scenario JSON weights.
"""

from abc import ABC, abstractmethod
from typing import Dict, List, Type


class ScoringRule(ABC):
    """Base class for all scheduling rules."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Name that matches the weight key in scenario JSON."""
        ...

    @abstractmethod
    def plan_score(self, plan: list, bus_id: str, context: dict) -> float:
        """Score a candidate charging plan during plan assignment.

        Lower score = better plan.

        ``context`` keys:
            station_loads : Dict[str, int]  — how many buses already assigned per station
            num_stops     : int             — len(plan)
        """
        ...

    @abstractmethod
    def queue_priority(self, bus_id: str, context: dict) -> float:
        """Compute priority score for a bus waiting in a station queue.

        Lower score = higher priority (charges first).

        ``context`` keys:
            total_wait           : float — accumulated wait across previous stations
            wait_in_queue        : float — time spent waiting in *this* queue
            operator             : str
            operator_total_waits : Dict[str, float]
            arrival_time         : float — when this bus arrived at the station
        """
        ...


# ---------------------------------------------------------------------------
# Built-in rules
# ---------------------------------------------------------------------------

class IndividualWaitRule(ScoringRule):
    """Minimise the worst-case wait for any single bus.

    Plan:  prefer fewer stops (less exposure to waiting).
    Queue: buses that have already waited longer get higher priority.
    """

    @property
    def name(self) -> str:
        return "individual"

    def plan_score(self, plan, bus_id, context):
        return len(plan)

    def queue_priority(self, bus_id, context):
        # More accumulated wait → more negative → charges first
        return -(context["total_wait"] + context["wait_in_queue"])


class OperatorFairnessRule(ScoringRule):
    """Keep wait times fair across operators.

    Plan:  prefer less-congested stations to spread operator load.
    Queue: operators with higher cumulative wait get priority.
    """

    @property
    def name(self) -> str:
        return "operator"

    def plan_score(self, plan, bus_id, context):
        loads = context.get("station_loads", {})
        return sum(loads.get(s, 0) for s in plan)

    def queue_priority(self, bus_id, context):
        op = context["operator"]
        return -context["operator_total_waits"].get(op, 0)


class OverallThroughputRule(ScoringRule):
    """Minimise total travel time across the whole network.

    Plan:  prefer fewer stops AND less-loaded stations.
    Queue: FIFO — the bus that arrived first charges first.
    """

    @property
    def name(self) -> str:
        return "overall"

    def plan_score(self, plan, bus_id, context):
        loads = context.get("station_loads", {})
        return len(plan) * 5 + sum(loads.get(s, 0) for s in plan)

    def queue_priority(self, bus_id, context):
        # Earlier arrival → lower value → higher priority
        return context["arrival_time"]


# ---------------------------------------------------------------------------
# Rule registry
# ---------------------------------------------------------------------------

_RULE_REGISTRY: Dict[str, Type[ScoringRule]] = {
    "individual": IndividualWaitRule,
    "operator": OperatorFairnessRule,
    "overall": OverallThroughputRule,
}


def register_rule(name: str, rule_class: Type[ScoringRule]) -> None:
    """Register a new scoring rule (or replace an existing one)."""
    _RULE_REGISTRY[name] = rule_class


def get_rule(name: str) -> ScoringRule:
    """Instantiate a rule by name."""
    if name not in _RULE_REGISTRY:
        raise ValueError(
            f"Unknown rule '{name}'. Registered: {list(_RULE_REGISTRY)}"
        )
    return _RULE_REGISTRY[name]()


def get_default_rules() -> List[ScoringRule]:
    """Return instances of all registered rules."""
    return [cls() for cls in _RULE_REGISTRY.values()]
