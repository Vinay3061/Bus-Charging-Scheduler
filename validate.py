"""Quick validation: run all 5 scenarios and check correctness."""

import sys
import io

# Force UTF-8 output on Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scheduler.loader import load_scenario, list_scenarios
from scheduler.engine import SchedulerEngine


def format_time(minutes):
    total = int(round(minutes))
    h, m = divmod(total, 60)
    return f"{h:02d}:{m:02d}"


def validate_scenario(path):
    scenario = load_scenario(path)
    engine = SchedulerEngine()
    result = engine.schedule(scenario)

    print(f"\n{'='*70}")
    print(f"  {scenario.name}")
    print(f"  Weights: ind={scenario.weights.individual}, "
          f"op={scenario.weights.operator}, "
          f"all={scenario.weights.overall}")
    print(f"  Buses: {len(scenario.buses)}")
    print(f"{'='*70}")

    errors = []

    for tl in result.bus_timelines:
        bus = tl.bus
        route = scenario.route
        defaults = scenario.bus_defaults
        cum = route.get_cumulative_distances(bus.direction)
        stops = route.get_ordered_stops(bus.direction)
        origin = stops[0]
        dest = stops[-1]

        # Check all legs are within range
        waypoints = [origin] + tl.charging_plan + [dest]
        for i in range(len(waypoints) - 1):
            leg = cum[waypoints[i + 1]] - cum[waypoints[i]]
            if leg > defaults.battery_range_km + 0.01:
                errors.append(
                    f"  ❌ {bus.id}: leg {waypoints[i]}→{waypoints[i+1]} = "
                    f"{leg} km > {defaults.battery_range_km} km range!"
                )

        print(f"  {bus.id:12s}  {bus.operator:10s}  "
              f"{'B→K' if 'Bengaluru' in bus.direction.split('->')[0] else 'K→B'}  "
              f"Dep {bus.departure}  "
              f"Stops: {','.join(tl.charging_plan):8s}  "
              f"Wait: {tl.total_wait_time:6.1f} min  "
              f"Arrive: {format_time(tl.arrival_time)}")

    # Check no overlapping charges at any station
    for sid, log in result.station_logs.items():
        for i in range(len(log.entries) - 1):
            curr = log.entries[i]
            nxt = log.entries[i + 1]
            if curr.charge_end > nxt.charge_start + 0.01:
                errors.append(
                    f"  ❌ Station {sid}: overlapping charges! "
                    f"{curr.bus_id} ends {format_time(curr.charge_end)} > "
                    f"{nxt.bus_id} starts {format_time(nxt.charge_start)}"
                )

    if errors:
        print("\n  ERRORS:")
        for e in errors:
            print(e)
    else:
        print(f"\n  ✅ All constraints satisfied. No range violations. No charger overlaps.")

    return len(errors) == 0


if __name__ == "__main__":
    scenario_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scenarios")
    files = list_scenarios(scenario_dir)

    all_ok = True
    for f in files:
        if not validate_scenario(f):
            all_ok = False

    print(f"\n{'='*70}")
    if all_ok:
        print("  🎉 ALL 5 SCENARIOS PASSED VALIDATION")
    else:
        print("  ⚠️  SOME SCENARIOS HAD ERRORS")
    print(f"{'='*70}")
