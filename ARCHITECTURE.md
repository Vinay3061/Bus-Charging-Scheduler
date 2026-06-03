# Architecture

## Scheduling Approach

### What: Greedy Plan Assignment + Event-Driven Simulation

The scheduler works in two phases:

1. **Plan assignment** — For each bus (processed in departure order), enumerate all valid charging plans and pick the best one using a weighted scoring function. "Valid" means no leg exceeds the battery range.

2. **Event-driven simulation** — With plans assigned, simulate all buses through the network. When multiple buses compete for a charger, a priority queue (scored by the same weighted rules) decides who charges first.

### Why this approach

| Alternative considered | Why not |
|----------------------|---------|
| **Constraint programming (OR-Tools)** | Mathematically optimal, but adding soft rules requires reformulating constraints. Heavy dependency. Overkill for the problem size. |
| **Genetic algorithm** | Good for large search spaces, but non-deterministic, harder to reason about results, difficult to explain in review. |
| **Integer linear programming** | Rigid — each new rule means reworking the mathematical formulation. Not "add a class and done." |
| **Pure FIFO simulation** | Too naive — doesn't optimise plan selection at all, just resolves conflicts. |

The greedy + simulation approach:
- **Scales linearly** in the number of buses × plans (O(n·p) for assignment, O(n·log n) for simulation)
- **Rules are additive** — adding a new rule never changes the engine, only the scoring
- **Easy to explain** — "we pick the best plan for each bus, then simulate and resolve conflicts using priorities"
- **Produces defensible results** — not optimal, but reasonable and deterministic

---

## Data Structure Design

### Self-Contained Scenario Files (JSON)

Each scenario JSON carries **everything** the scheduler needs:

```
scenario.json
├── name, description
├── route
│   ├── name, endpoints
│   ├── stations[] — id, chargers (per station)
│   └── segments[] — from, to, distance_km
├── bus_defaults — battery_range_km, charging_time_min, speed_kmh
├── weights — individual, operator, overall (+ any custom weights)
├── operators[]
└── buses[] — id, operator, direction, departure
```

### Why each field exists

| Field | Purpose | What changes it handles |
|-------|---------|------------------------|
| `route.stations[].chargers` | Number of chargers per station | Multi-charger stations without code changes |
| `route.segments[]` | Ordered list of (from, to, distance) | Adding/removing stations, changing distances |
| `bus_defaults.speed_kmh` | Bus speed | Variable speeds (currently uniform) |
| `bus_defaults.battery_range_km` | Battery capacity | Different bus models with different ranges |
| `bus_defaults.charging_time_min` | Charging duration | Faster/slower chargers |
| `weights.*` | Tunable objective weights | Operational tuning without code changes |
| `operators[]` | List of operators | Adding new operators |
| `buses[].operator` | Which operator owns this bus | Operator-level scheduling decisions |
| `buses[].direction` | Travel direction string | Multi-route support (different direction strings) |

---

## Anticipated Future Changes

This is the list of changes I anticipated when designing the data structure, and how the design handles each **without code changes** (unless noted):

### Data-only changes (zero code changes)

| Change | How the design handles it |
|--------|--------------------------|
| **Add a 5th charging station (E)** | Add a station to `route.stations[]` and update `segments[]`. Plan generator dynamically enumerates subsets of whatever stations exist. |
| **Change distances between stations** | Edit `segments[].distance_km`. All downstream computation uses these values. |
| **Different bus speed** | Change `bus_defaults.speed_kmh`. Travel times recompute automatically. |
| **Different battery range** | Change `bus_defaults.battery_range_km`. Plan generator adjusts valid plans. |
| **Different charging time** | Change `bus_defaults.charging_time_min`. Simulation adjusts. |
| **More buses** | Add entries to `buses[]`. No hardcoded limit. |
| **More operators** | Add to `operators[]` and use in `buses[].operator`. |
| **Change weight values** | Edit `weights` object. One place, one value. |
| **Multi-charger stations** | Change `stations[].chargers` from 1 to N. *(Simulation would need a small update to track N charger slots instead of 1 — this is the one anticipated change that requires a minor code update.)* |
| **Add a new weight dimension** | Add a new key to `weights` (e.g., `"priority_bus": 1.5`). The engine reads weights dynamically via `getattr`. |

### Rule-only changes (one class + one registration line)

| Change | How to implement |
|--------|-----------------|
| **Priority buses** | New rule class that gives priority buses a large negative queue score. Register it. Add weight to JSON. |
| **Time-of-day electricity costs** | New rule that penalises charging during peak hours. Score depends on `charge_start` time. |
| **Driver shift constraints** | New rule that penalises trips exceeding shift duration. Score depends on `total_travel_time`. |
| **Per-operator SLA** | New rule that enforces max wait per operator. Score based on operator's worst-case wait. |

### Structural changes (require code updates, but localised)

| Change | What needs to change |
|--------|---------------------|
| **Multiple chargers per station** | Update `Simulator._start_charging` and `charger_free_at` to track N slots instead of 1. Data model already supports it (`Station.chargers`). |
| **Multiple routes sharing stations** | Load multiple scenarios or extend the route model to support branches. Simulator processes events across all routes. |
| **Variable speed per segment** | Add `speed_kmh` to `Segment` dataclass. Update travel time calculation in simulator (currently uses `bus_defaults.speed_kmh`). |
| **Per-bus battery range** | Add `battery_range_km` to `Bus` dataclass. Plan generator already accepts it as parameter. |
| **Partial charging** | Change `ChargingEvent` to track charge amount. Update simulator to compute partial charge durations. |

---

## How to Change a Weight

**One place. One value.**

```json
// In any scenario JSON file:
{
  "weights": {
    "individual": 1.0,
    "operator": 2.0,    // ← changed from 1.0 to 2.0
    "overall": 1.0
  }
}
```

The engine reads weights dynamically:
```python
# In engine.py — this line reads whatever weights exist:
score = sum(
    getattr(weights, rule.name, 0) * rule.plan_score(plan, bus_id, ctx)
    for rule in self.rules
)
```

No weight is hardcoded anywhere else.

---

## How to Add a New Rule

### Step 1: Define the rule (one class)

```python
# scheduler/rules.py (or a new file)

class ElectricityCostRule(ScoringRule):
    """Prefer charging during off-peak hours (22:00–06:00)."""

    @property
    def name(self) -> str:
        return "electricity_cost"

    def plan_score(self, plan, bus_id, context):
        return 0  # plan selection not affected

    def queue_priority(self, bus_id, context):
        arrival = context["arrival_time"]
        hour = (arrival / 60) % 24
        # Off-peak (22–06): lower score = higher priority
        if 22 <= hour or hour < 6:
            return -10  # prefer off-peak
        return 0
```

### Step 2: Register it (one line)

```python
register_rule("electricity_cost", ElectricityCostRule)
```

### Step 3: Add weight to scenario JSON

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 1.0,
    "overall": 1.0,
    "electricity_cost": 1.5
  }
}
```

**Done.** The engine picks it up automatically. No other code changes.

---

## Assumptions

1. **Speed**: All buses travel at 60 km/h (configurable in JSON). No traffic variation.
2. **No overtaking**: Buses don't pass each other on segments. This doesn't affect scheduling since segment travel is independent.
3. **Immediate availability**: A bus can charge as soon as it arrives at a station if the charger is free.
4. **Queue discipline**: When a charger becomes free, the bus with the highest priority score (from the weighted rules) goes next.
5. **No partial charges**: Charging always fills the battery to full (per the spec: "Charging: always to full, takes 25 minutes").
6. **Wait at station**: If a bus must wait for a charger, it waits at that station — no rerouting to a different station.
7. **Departure time**: Buses depart their origin exactly at the scheduled time, regardless of any system state.
8. **Greedy plan assignment**: Plans are assigned in departure-time order. This means earlier-departing buses get first pick of less-congested stations. This is a deliberate design choice — early buses should generally get smoother rides since they encounter less contention.
