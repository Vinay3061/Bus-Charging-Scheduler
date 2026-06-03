# Bus Charging Scheduler

A Python + Streamlit application that schedules electric bus charging across stations on the Bengaluru–Kochi route. Built with a pluggable rule-based engine designed to scale.

## Quick Start

### Prerequisites
- Python 3.9+

### Run Locally

```bash
# Clone the repo
git clone <your-repo-url>
cd assignment1

# Install dependencies
pip install -r requirements.txt

### Run the Streamlit App

```bash
# Run the app
python -m streamlit run app.py
```

The app will open at `http://localhost:8501`.

### Run Automated Tests

To ensure the engine hasn't been broken by new changes, run the automated test suite (verifies range constraints and charger overlaps):

```bash
python -m unittest -v test_scheduler.py
```

### Run Visual Validator (Terminal)

If you want to view a large, text-based visual printout of all 20 buses, their wait times, and charging plans directly in your terminal, run the validation script in UTF-8 mode:

```bash
python -X utf8 validate.py
```

### Hosted Version
[Streamlit Community Cloud link — add after deployment]

---

## How to Change a Weight

Weights live in **one place**: the `"weights"` object in each scenario JSON file.

### Option 1: Edit the JSON file

Open any scenario file (e.g., `scenarios/scenario_1.json`) and change the weight values:

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 2.0,
    "overall": 0.5
  }
}
```

Restart the app. The scheduler will automatically use the new weights.

### What each weight does

| Weight | Effect |
|--------|--------|
| `individual` | Higher → prioritises buses that have waited longest (fairness to individual buses) |
| `operator` | Higher → prioritises operators whose fleet has accumulated more wait (operator fairness) |
| `overall` | Higher → favours FIFO ordering at stations (minimises total network travel time) |

---

## How to Add a New Rule

Adding a rule requires **two things**: a Python class and one line of registration.

### Example: Add a "priority bus" rule

Buses marked as priority should charge first at any station.

**Step 1** — Create the rule class (in `scheduler/rules.py` or a new file):

```python
from scheduler.rules import ScoringRule, register_rule

class PriorityBusRule(ScoringRule):
    """Give priority buses preferential charger access."""

    @property
    def name(self) -> str:
        return "priority_bus"

    def plan_score(self, plan, bus_id, context):
    
        return 0

    def queue_priority(self, bus_id, context):
  
        is_priority = context.get("is_priority", False)
        return -1000 if is_priority else 0

# Register it
register_rule("priority_bus", PriorityBusRule)
```

**Step 2** — Add the weight to your scenario JSON:

```json
{
  "weights": {
    "individual": 1.0,
    "operator": 1.0,
    "overall": 1.0,
    "priority_bus": 2.0
  }
}
```

That's it. No engine changes. The scheduler will pick up the new rule and weight automatically.

---

## Project Structure

```
├── app.py                    # Streamlit UI
├── requirements.txt          # Dependencies
├── README.md                 # This file
├── ARCHITECTURE.md           # Design rationale & future-proofing
├── scheduler/
│   ├── models.py             # Data classes (input + output)
│   ├── plan_generator.py     # Valid charging plan enumeration
│   ├── rules.py              # Pluggable scoring rules + registry
│   ├── simulator.py          # Event-driven simulation engine
│   ├── engine.py             # Orchestrator (plan assignment → simulation)
│   └── loader.py             # JSON scenario loader
└── scenarios/
    ├── scenario_1.json       # Even spacing
    ├── scenario_2.json       # Bunched start
    ├── scenario_3.json       # Asymmetric load
    ├── scenario_4.json       # Operator-heavy
    └── scenario_5.json       # Worst case convergence
```

## Scenarios

| # | Name | Buses | Key Test |
|---|------|-------|----------|
| 1 | Even spacing | 20 (10+10) | Baseline — even 15-min departures |
| 2 | Bunched start | 20 (10+10) | Tight 8-min clusters → early contention |
| 3 | Asymmetric load | 14 (10+4) | Uneven traffic across directions |
| 4 | Operator-heavy | 20 (10+10) | KPN dominates BK fleet; operator weight = 2.0 |
| 5 | Worst case | 20 (10+10) | All buses in 72-min window → max contention |
