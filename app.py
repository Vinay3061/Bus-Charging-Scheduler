"""Bus Charging Scheduler — Streamlit App.

Pick a scenario → see the input → see what the scheduler decided.
"""

import os
import streamlit as st
import pandas as pd

from scheduler.loader import load_scenario, list_scenarios
from scheduler.engine import SchedulerEngine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def format_time(minutes: float) -> str:
    """Convert minutes-from-midnight to HH:MM (handles next-day wrap)."""
    total = int(round(minutes))
    h, m = divmod(total, 60)
    days = h // 24
    h = h % 24
    suffix = f" +{days}d" if days > 0 else ""
    return f"{h:02d}:{m:02d}{suffix}"


def short_direction(direction: str) -> str:
    """'Bengaluru->Kochi' → 'B→K'"""
    parts = direction.split("->")
    return f"{parts[0][0]}→{parts[1][0]}"


# ---------------------------------------------------------------------------
# Page config & styles
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Bus Charging Scheduler",
    page_icon="🚌",
    layout="wide",
)

st.markdown("""
<style>
    /* --- Global --- */
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
    html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

    /* --- Header --- */
    .main-title {
        font-size: 2.2rem;
        font-weight: 700;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0.2rem;
    }
    .subtitle {
        color: #6b7280;
        font-size: 1rem;
        margin-bottom: 1.5rem;
    }

    /* --- Metric cards --- */
    .metric-row {
        display: flex;
        gap: 1rem;
        margin-bottom: 1.5rem;
    }
    .metric-card {
        background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1rem 1.4rem;
        flex: 1;
    }
    .metric-card .label {
        font-size: 0.75rem;
        color: #64748b;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        font-weight: 600;
    }
    .metric-card .value {
        font-size: 1.3rem;
        font-weight: 700;
        color: #1e293b;
        margin-top: 0.2rem;
    }

    /* --- Route diagram --- */
    .route-diagram {
        background: linear-gradient(135deg, #ede9fe 0%, #e0e7ff 100%);
        border-radius: 12px;
        padding: 1.2rem 1.5rem;
        font-size: 1rem;
        font-weight: 500;
        color: #4338ca;
        margin-bottom: 1rem;
        text-align: center;
        letter-spacing: 0.02em;
    }

    /* --- Section headers --- */
    .section-header {
        font-size: 1.3rem;
        font-weight: 700;
        color: #1e293b;
        margin-top: 2rem;
        margin-bottom: 0.8rem;
        padding-bottom: 0.4rem;
        border-bottom: 2px solid #e2e8f0;
    }

    /* --- Operator badges --- */
    .op-kpn { color: #dc2626; font-weight: 600; }
    .op-freshbus { color: #059669; font-weight: 600; }
    .op-flixbus { color: #2563eb; font-weight: 600; }

    /* --- Weight pills --- */
    .weight-pill {
        display: inline-block;
        background: #f1f5f9;
        border: 1px solid #cbd5e1;
        border-radius: 20px;
        padding: 0.3rem 0.9rem;
        font-size: 0.85rem;
        font-weight: 500;
        color: #475569;
        margin-right: 0.5rem;
    }
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Title
# ---------------------------------------------------------------------------

st.markdown('<div class="main-title">🚌 Bus Charging Scheduler</div>', unsafe_allow_html=True)
st.markdown('<div class="subtitle">Select a scenario to view the input data and the scheduler\'s charging plan.</div>', unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Scenario selector
# ---------------------------------------------------------------------------

SCENARIO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scenarios")
scenario_files = list_scenarios(SCENARIO_DIR)

# Build name→path mapping
scenario_map = {}
for path in scenario_files:
    sc = load_scenario(path)
    scenario_map[sc.name] = path

selected_name = st.selectbox(
    "Select Scenario",
    list(scenario_map.keys()),
    index=0,
    key="scenario_selector",
)

# ---------------------------------------------------------------------------
# Load & schedule
# ---------------------------------------------------------------------------

scenario = load_scenario(scenario_map[selected_name])
engine = SchedulerEngine()
result = engine.schedule(scenario)


# ---------------------------------------------------------------------------
# Section 1: Scenario Input
# ---------------------------------------------------------------------------

st.markdown('<div class="section-header">📋 Scenario Input</div>', unsafe_allow_html=True)

# Description
st.markdown(f"**{scenario.description}**")

# Route diagram
segments = scenario.route.segments
route_parts = [segments[0].from_stop]
for seg in segments:
    route_parts.append(f"—({seg.distance_km} km)→")
    route_parts.append(seg.to_stop)
route_str = " ".join(route_parts)
st.markdown(f'<div class="route-diagram">{route_str}</div>', unsafe_allow_html=True)

# Metrics row
col1, col2, col3, col4 = st.columns(4)
with col1:
    st.markdown(f"""<div class="metric-card">
        <div class="label">Speed</div>
        <div class="value">{int(scenario.bus_defaults.speed_kmh)} km/h</div>
    </div>""", unsafe_allow_html=True)
with col2:
    st.markdown(f"""<div class="metric-card">
        <div class="label">Battery Range</div>
        <div class="value">{int(scenario.bus_defaults.battery_range_km)} km</div>
    </div>""", unsafe_allow_html=True)
with col3:
    st.markdown(f"""<div class="metric-card">
        <div class="label">Charge Time</div>
        <div class="value">{int(scenario.bus_defaults.charging_time_min)} min</div>
    </div>""", unsafe_allow_html=True)
with col4:
    st.markdown(f"""<div class="metric-card">
        <div class="label">Total Distance</div>
        <div class="value">{int(scenario.route.total_distance)} km</div>
    </div>""", unsafe_allow_html=True)

# Weights
weights = scenario.weights
st.markdown(
    f'<span class="weight-pill">⚖️ Individual: {weights.individual}</span>'
    f'<span class="weight-pill">🏢 Operator: {weights.operator}</span>'
    f'<span class="weight-pill">🌐 Overall: {weights.overall}</span>',
    unsafe_allow_html=True,
)

st.write("")  # spacing

# Bus table
bus_rows = []
for b in scenario.buses:
    bus_rows.append({
        "Bus ID": b.id,
        "Operator": b.operator.upper(),
        "Direction": short_direction(b.direction),
        "Departure": b.departure,
    })

st.dataframe(
    pd.DataFrame(bus_rows),
    use_container_width=True,
    hide_index=True,
)


# ---------------------------------------------------------------------------
# Section 2: Per-Bus Timetable
# ---------------------------------------------------------------------------

st.markdown('<div class="section-header">🚌 Per-Bus Timetable</div>', unsafe_allow_html=True)

# Summary table
summary_rows = []
for tl in result.bus_timelines:
    summary_rows.append({
        "Bus ID": tl.bus.id,
        "Operator": tl.bus.operator.upper(),
        "Direction": short_direction(tl.bus.direction),
        "Departure": format_time(tl.departure_time),
        "Charging Stops": " → ".join(tl.charging_plan) if tl.charging_plan else "None",
        "Total Wait (min)": round(tl.total_wait_time, 1),
        "Arrival": format_time(tl.arrival_time),
        "Trip Duration (min)": round(tl.total_travel_time, 1),
    })

st.dataframe(
    pd.DataFrame(summary_rows),
    use_container_width=True,
    hide_index=True,
)

# Expandable per-bus detail
st.markdown("**Detailed Timeline** *(expand any bus below)*")

for tl in result.bus_timelines:
    label = (
        f"{tl.bus.id}  ({tl.bus.operator.upper()})  "
        f"{short_direction(tl.bus.direction)}  "
        f"Wait: {round(tl.total_wait_time, 1)} min"
    )
    with st.expander(label):
        events = []

        # Departure
        origin = tl.bus.direction.split("->")[0]
        events.append({
            "Time": format_time(tl.departure_time),
            "Location": origin,
            "Event": "🟢 Depart",
            "Details": f"Range: {int(scenario.bus_defaults.battery_range_km)} km",
        })

        # Charging events
        cum = scenario.route.get_cumulative_distances(tl.bus.direction)
        prev_stop = origin
        for cev in tl.charging_events:
            # Arrive at station
            events.append({
                "Time": format_time(cev.arrival_time),
                "Location": f"Station {cev.station_id}",
                "Event": "📍 Arrive",
                "Details": f"Range left: {round(cev.remaining_range_km, 1)} km",
            })
            # Wait (if any)
            if cev.wait_time > 0.5:
                events.append({
                    "Time": "",
                    "Location": f"Station {cev.station_id}",
                    "Event": "⏳ Wait",
                    "Details": f"{round(cev.wait_time, 1)} min",
                })
            # Charge
            events.append({
                "Time": f"{format_time(cev.charge_start)} – {format_time(cev.charge_end)}",
                "Location": f"Station {cev.station_id}",
                "Event": "🔋 Charge",
                "Details": f"Range → {int(scenario.bus_defaults.battery_range_km)} km",
            })

        # Arrival at destination
        dest = tl.bus.direction.split("->")[1]
        events.append({
            "Time": format_time(tl.arrival_time),
            "Location": dest,
            "Event": "🏁 Arrive",
            "Details": f"Trip: {round(tl.total_travel_time, 1)} min total",
        })

        st.dataframe(
            pd.DataFrame(events),
            use_container_width=True,
            hide_index=True,
        )


# ---------------------------------------------------------------------------
# Section 3: Per-Station View
# ---------------------------------------------------------------------------

st.markdown('<div class="section-header">🔌 Per-Station Charging Order</div>', unsafe_allow_html=True)

station_ids = scenario.route.get_station_ids()
tabs = st.tabs([f"Station {sid}" for sid in station_ids])

for tab, sid in zip(tabs, station_ids):
    with tab:
        log = result.station_logs.get(sid)
        if log and log.entries:
            rows = []
            for i, entry in enumerate(log.entries, 1):
                rows.append({
                    "#": i,
                    "Bus ID": entry.bus_id,
                    "Operator": entry.operator.upper(),
                    "Direction": short_direction(entry.direction),
                    "Arrival": format_time(entry.arrival_time),
                    "Wait (min)": round(entry.wait_time, 1),
                    "Charge Start": format_time(entry.charge_start),
                    "Charge End": format_time(entry.charge_end),
                })
            st.dataframe(
                pd.DataFrame(rows),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info(f"No buses charged at station {sid}.")
