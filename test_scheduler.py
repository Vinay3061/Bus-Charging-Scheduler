"""Unit tests for the bus charging scheduler.

Run with: python -m unittest test_scheduler.py
"""

import unittest
import os
import sys

# Ensure the local package is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scheduler.loader import load_scenario, list_scenarios
from scheduler.engine import SchedulerEngine
from scheduler.models import Bus, Route, Station, Segment, BusDefaults
from scheduler.plan_generator import generate_valid_plans
from scheduler.rules import IndividualWaitRule


class TestPlanGenerator(unittest.TestCase):
    def setUp(self):
        self.route = Route(
            name="TestRoute",
            endpoints=["A", "E"],
            stations=[
                Station(id="B", chargers=1),
                Station(id="C", chargers=1),
                Station(id="D", chargers=1),
            ],
            segments=[
                Segment("A", "B", distance_km=100),
                Segment("B", "C", distance_km=100),
                Segment("C", "D", distance_km=100),
                Segment("D", "E", distance_km=100),
            ]
        )
        self.defaults = BusDefaults(battery_range_km=250, charging_time_min=25, speed_kmh=60)
        self.bus = Bus(id="bus-1", operator="test", direction="A->E", departure="10:00")

    def test_valid_plans(self):
        """Test generation of valid charging plans based on battery range."""
        plans = generate_valid_plans(self.bus, self.route, self.defaults)
        
        # Total distance is 400km. Range is 250km.
        # It must charge at least once. 
        # Leg without charging: 400km > 250km (Invalid)
        self.assertNotIn([], plans)
        
        # Valid 1-stop plans: 
        # B: A->B (100) and B->E (300) -- B->E is > 250! Invalid.
        # C: A->C (200) and C->E (200) -- Valid!
        # D: A->D (300) and D->E (100) -- A->D is > 250! Invalid.
        self.assertIn(['C'], plans)
        self.assertNotIn(['B'], plans)
        self.assertNotIn(['D'], plans)

        # Valid 2-stop plans:
        # B,C: A->B (100), B->C (100), C->E (200) -- Valid!
        # B,D: A->B (100), B->D (200), D->E (100) -- Valid!
        # C,D: A->C (200), C->D (100), D->E (100) -- Valid!
        self.assertIn(['B', 'C'], plans)
        self.assertIn(['B', 'D'], plans)
        self.assertIn(['C', 'D'], plans)


class TestScoringRules(unittest.TestCase):
    def test_individual_wait_rule(self):
        """Test that the rule prefers buses that have waited longer."""
        rule = IndividualWaitRule()
        
        ctx_long_wait = {"total_wait": 50, "wait_in_queue": 10}
        ctx_short_wait = {"total_wait": 0, "wait_in_queue": 10}
        
        score1 = rule.queue_priority("bus-1", ctx_long_wait)
        score2 = rule.queue_priority("bus-2", ctx_short_wait)
        
        # Lower score is higher priority
        self.assertLess(score1, score2)


class TestScenariosValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scenario_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scenarios")
        cls.scenario_files = list_scenarios(scenario_dir)

    def test_all_scenarios(self):
        """Run all JSON scenarios and verify no constraints are violated."""
        engine = SchedulerEngine()
        
        for path in self.scenario_files:
            with self.subTest(scenario=os.path.basename(path)):
                scenario = load_scenario(path)
                result = engine.schedule(scenario)
                
                # 1. Check Range Constraints
                self._check_range_constraints(scenario, result)
                
                # 2. Check Overlapping Charges Constraints
                self._check_charger_overlap(result)

    def _check_range_constraints(self, scenario, result):
        route = scenario.route
        defaults = scenario.bus_defaults
        
        for tl in result.bus_timelines:
            bus = tl.bus
            cum = route.get_cumulative_distances(bus.direction)
            stops = route.get_ordered_stops(bus.direction)
            
            waypoints = [stops[0]] + tl.charging_plan + [stops[-1]]
            for i in range(len(waypoints) - 1):
                leg_dist = cum[waypoints[i + 1]] - cum[waypoints[i]]
                self.assertLessEqual(
                    leg_dist, 
                    defaults.battery_range_km + 0.01,
                    f"Bus {bus.id} ran out of range on leg {waypoints[i]}->{waypoints[i+1]}"
                )

    def _check_charger_overlap(self, result):
        for sid, log in result.station_logs.items():
            entries = log.entries
            for i in range(len(entries) - 1):
                curr = entries[i]
                nxt = entries[i + 1]
                
                self.assertLessEqual(
                    curr.charge_end, 
                    nxt.charge_start + 0.01,
                    f"Station {sid}: Overlapping charges! {curr.bus_id} ends at {curr.charge_end}, but {nxt.bus_id} starts at {nxt.charge_start}"
                )


if __name__ == "__main__":
    unittest.main()
