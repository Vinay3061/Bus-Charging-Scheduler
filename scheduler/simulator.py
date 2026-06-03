"""Event-driven simulation engine.

Given a set of plan assignments (bus → list of stations), this module
runs a discrete-event simulation that:
  - computes exact arrival/departure times at every station
  - resolves charger conflicts using priority scoring from the rules
  - produces a ``ScheduleResult`` with per-bus timelines and per-station logs
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .models import (
    Bus,
    BusTimeline,
    ChargingEvent,
    Route,
    BusDefaults,
    Scenario,
    ScheduleResult,
    StationLog,
    StationLogEntry,
    Weights,
)
from .rules import ScoringRule


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

@dataclass(order=True)
class _Event:
    """Priority-queue event.  Ordered by (time, priority, sequence)."""
    time: float
    priority: int = field(compare=True)      # 0 for finish, 1 for arrive
    seq: int = field(compare=True)
    kind: str = field(compare=False)         # "arrive" | "finish"
    bus_id: str = field(compare=False, default="")
    station_id: str = field(compare=False, default="")
    remaining_range: float = field(compare=False, default=0.0)


class _BusState:
    """Mutable per-bus state during simulation."""
    __slots__ = (
        "bus", "plan", "plan_idx", "charging_events",
        "total_wait", "arrival_time",
    )

    def __init__(self, bus: Bus, plan: List[str]):
        self.bus = bus
        self.plan = plan
        self.plan_idx: int = 0
        self.charging_events: List[ChargingEvent] = []
        self.total_wait: float = 0.0
        self.arrival_time: Optional[float] = None


# ---------------------------------------------------------------------------
# Simulator
# ---------------------------------------------------------------------------

class Simulator:
    """Run an event-driven simulation of the bus network."""

    def __init__(self, scenario: Scenario, rules: List[ScoringRule]):
        self.scenario = scenario
        self.rules = rules
        self._seq = 0  # tie-breaker for the event heap

    # -- public API ---------------------------------------------------------

    def simulate(self, plan_assignments: Dict[str, List[str]]) -> ScheduleResult:
        """Simulate all buses with their assigned charging plans.

        Args:
            plan_assignments: ``{bus_id: [station_id, ...]}`` in visit order.

        Returns:
            A fully-populated ``ScheduleResult``.
        """
        route = self.scenario.route
        defaults = self.scenario.bus_defaults
        weights = self.scenario.weights

        # Per-station state
        charger_free_at: Dict[str, float] = {s.id: 0.0 for s in route.stations}
        station_queues: Dict[str, List[Tuple[str, float, float]]] = {
            s.id: [] for s in route.stations
        }

        # Per-bus state
        bus_states: Dict[str, _BusState] = {}
        operator_total_waits: Dict[str, float] = {
            op: 0.0 for op in self.scenario.operators
        }

        # Seed the event queue
        events: List[_Event] = []
        self._seq = 0

        for bus in self.scenario.buses:
            plan = plan_assignments[bus.id]
            state = _BusState(bus, plan)
            bus_states[bus.id] = state

            cum = route.get_cumulative_distances(bus.direction)

            if plan:
                first = plan[0]
                dist = cum[first]
                travel = dist / defaults.speed_kmh * 60
                arr = bus.departure_minutes + travel
                rng = defaults.battery_range_km - dist
                self._push(events, arr, "arrive", bus.id, first, rng)
            else:
                # Straight to destination (shouldn't happen for 540 km / 240 range)
                travel = route.total_distance / defaults.speed_kmh * 60
                state.arrival_time = bus.departure_minutes + travel

        # Main event loop
        while events:
            ev = heapq.heappop(events)
            state = bus_states[ev.bus_id]

            if ev.kind == "arrive":
                sid = ev.station_id
                if charger_free_at[sid] <= ev.time and not station_queues[sid]:
                    # Charger free AND no queue → start immediately
                    self._start_charging(
                        events, state, sid, ev.time, ev.time,
                        ev.remaining_range, defaults, charger_free_at,
                    )
                else:
                    # Charger busy OR queue exists → join the queue
                    station_queues[sid].append(
                        (ev.bus_id, ev.time, ev.remaining_range)
                    )
                    # If charger is actually free but queue existed,
                    # we need to trigger serving the queue now
                    if charger_free_at[sid] <= ev.time:
                        nxt_id, nxt_arr, nxt_rng = self._pick_from_queue(
                            station_queues[sid], bus_states,
                            operator_total_waits, ev.time, weights,
                        )
                        nxt_state = bus_states[nxt_id]
                        wait = ev.time - nxt_arr
                        nxt_state.total_wait += wait
                        operator_total_waits[nxt_state.bus.operator] += wait

                        self._start_charging(
                            events, nxt_state, sid, nxt_arr, ev.time,
                            nxt_rng, defaults, charger_free_at,
                        )

            elif ev.kind == "finish":
                sid = ev.station_id
                # Advance bus to next stop
                self._advance(events, state, sid, ev.time, route, defaults)

                # Serve next bus in queue (if any)
                if station_queues[sid]:
                    # Need to check if the charger is actually free!
                    # Wait, we just finished. The charger MUST be free at this time.
                    # Or is it? What if charger_free_at > ev.time because another event started it?
                    if charger_free_at[sid] <= ev.time:
                        nxt_id, nxt_arr, nxt_rng = self._pick_from_queue(
                            station_queues[sid], bus_states,
                            operator_total_waits, ev.time, weights,
                        )
                        nxt_state = bus_states[nxt_id]
                        wait = ev.time - nxt_arr
                        nxt_state.total_wait += wait
                        operator_total_waits[nxt_state.bus.operator] += wait

                        self._start_charging(
                            events, nxt_state, sid, nxt_arr, ev.time,
                            nxt_rng, defaults, charger_free_at,
                        )

        return self._build_result(bus_states)

    # -- internal helpers ---------------------------------------------------

    def _push(self, heap, time, kind, bus_id, station_id="", rng=0.0):
        self._seq += 1
        priority = 0 if kind == "finish" else 1
        heapq.heappush(heap, _Event(time, priority, self._seq, kind, bus_id, station_id, rng))

    def _start_charging(self, heap, state, sid, arr_time, charge_start,
                         remaining, defaults, charger_free_at):
        charge_end = charge_start + defaults.charging_time_min
        wait = charge_start - arr_time

        state.charging_events.append(ChargingEvent(
            station_id=sid,
            arrival_time=arr_time,
            wait_time=wait,
            charge_start=charge_start,
            charge_end=charge_end,
            remaining_range_km=remaining,
        ))

        charger_free_at[sid] = charge_end
        self._push(heap, charge_end, "finish", state.bus.id, sid)

    def _advance(self, heap, state, from_sid, current_time, route, defaults):
        """Move bus from *from_sid* to its next charging station or destination."""
        bus = state.bus
        plan = state.plan
        state.plan_idx += 1

        cum = route.get_cumulative_distances(bus.direction)
        from_dist = cum[from_sid]

        if state.plan_idx < len(plan):
            nxt = plan[state.plan_idx]
            dist = cum[nxt] - from_dist
            travel = dist / defaults.speed_kmh * 60
            arr = current_time + travel
            rng = defaults.battery_range_km - dist
            self._push(heap, arr, "arrive", bus.id, nxt, rng)
        else:
            # Head to destination
            stops = route.get_ordered_stops(bus.direction)
            dest_dist = cum[stops[-1]] - from_dist
            travel = dest_dist / defaults.speed_kmh * 60
            state.arrival_time = current_time + travel

    def _pick_from_queue(self, queue, bus_states, op_waits, now, weights):
        """Select the highest-priority bus from a station queue."""
        if len(queue) == 1:
            return queue.pop(0)

        best_idx = 0
        best_score = float("inf")

        for i, (bid, arr, rng) in enumerate(queue):
            st = bus_states[bid]
            ctx = {
                "total_wait": st.total_wait,
                "wait_in_queue": now - arr,
                "operator": st.bus.operator,
                "operator_total_waits": op_waits,
                "arrival_time": arr,
            }
            score = sum(
                getattr(weights, rule.name, 0) * rule.queue_priority(bid, ctx)
                for rule in self.rules
            )
            if score < best_score:
                best_score = score
                best_idx = i

        return queue.pop(best_idx)

    def _build_result(self, bus_states: Dict[str, _BusState]) -> ScheduleResult:
        timelines: List[BusTimeline] = []
        station_entries: Dict[str, List[StationLogEntry]] = {
            s.id: [] for s in self.scenario.route.stations
        }

        for bid, st in bus_states.items():
            bus = st.bus
            dep = bus.departure_minutes
            arr = st.arrival_time if st.arrival_time is not None else dep

            timelines.append(BusTimeline(
                bus=bus,
                charging_plan=st.plan,
                charging_events=st.charging_events,
                departure_time=dep,
                arrival_time=arr,
                total_wait_time=st.total_wait,
                total_travel_time=arr - dep,
            ))

            for ev in st.charging_events:
                station_entries[ev.station_id].append(StationLogEntry(
                    bus_id=bus.id,
                    operator=bus.operator,
                    direction=bus.direction,
                    arrival_time=ev.arrival_time,
                    wait_time=ev.wait_time,
                    charge_start=ev.charge_start,
                    charge_end=ev.charge_end,
                ))

        station_logs: Dict[str, StationLog] = {}
        for sid, entries in station_entries.items():
            entries.sort(key=lambda e: e.charge_start)
            station_logs[sid] = StationLog(station_id=sid, entries=entries)

        timelines.sort(key=lambda t: (t.bus.direction, t.departure_time))

        return ScheduleResult(
            scenario=self.scenario,
            bus_timelines=timelines,
            station_logs=station_logs,
        )
