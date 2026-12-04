from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "databases" / "shadowburn.db"

st.set_page_config(page_title="Beyond Miles | Inventory", page_icon="📦", layout="wide")


def connect() -> sqlite3.Connection:
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DB_PATH}. Run the database initialisation step first.")
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def fetch_df(sql: str, params: tuple = ()) -> pd.DataFrame:
    with connect() as conn:
        return pd.read_sql_query(sql, conn, params=params)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def record_audit(conn: sqlite3.Connection, action: str, entity_type: str, entity_id: str, after_value: str) -> None:
    conn.execute(
        """INSERT INTO audit_log
        (audit_id, occurred_at_utc, user_id, action, entity_type, entity_id,
         after_value_json, source_ip_or_device, result)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (str(uuid.uuid4()), utc_now(), "LOCAL_PROTOTYPE_USER", action, entity_type,
         entity_id, after_value, "LOCAL_DEVICE", "SUCCESS"),
    )


st.title("Beyond Miles")
st.subheader("Inventory Management")
st.caption("Local prototype · Northeast India · Operational data is not connected yet")
st.warning(
    "This is a local prototype without user authentication or cloud security. "
    "Use demo records only for now. Do not enter sensitive facility coordinates or live vehicle positions."
)

try:
    with connect() as conn:
        outpost_count = conn.execute("SELECT COUNT(*) FROM outposts WHERE is_active = 1").fetchone()[0]
        item_count = conn.execute("SELECT COUNT(*) FROM inventory_items WHERE is_active = 1").fetchone()[0]
        pending_count = conn.execute("SELECT COUNT(*) FROM stock_transactions WHERE verification_status = 'PENDING'").fetchone()[0]
        verified_count = conn.execute("SELECT COUNT(*) FROM stock_transactions WHERE verification_status = 'VERIFIED'").fetchone()[0]
except Exception as exc:
    st.error(f"Database check failed: {exc}")
    st.stop()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Active outposts", outpost_count)
m2.metric("Active inventory items", item_count)
m3.metric("Verified transactions", verified_count)
m4.metric("Awaiting verification", pending_count)


tab_overview, tab_outposts, tab_items, tab_entry, tab_review, tab_map, tab_vehicles = st.tabs(
    [
        "Overview", "Outposts", "Item catalogue", "Stock entry", "Verify entries",
        "Regional map & weather", "Vehicle GPS & scenarios"
    ]
)

with tab_overview:
    st.markdown("### Verified stock balances")
    st.caption("Balances include only transactions marked VERIFIED. Pending entries are excluded.")
    stock_df = fetch_df(
        """SELECT o.outpost_name AS Outpost, r.state_name AS State,
                  i.item_name AS Item, c.category_name AS Category,
                  v.current_quantity AS Balance, v.unit_of_measure AS Unit,
                  i.default_reorder_level AS Reorder_Level
           FROM verified_current_stock v
           JOIN outposts o ON o.outpost_id = v.outpost_id
           JOIN regions r ON r.state_code = o.state_code
           JOIN inventory_items i ON i.item_id = v.item_id
           JOIN inventory_categories c ON c.category_id = i.category_id
           WHERE o.is_active = 1 AND i.is_active = 1
           ORDER BY r.state_name, o.outpost_name, i.item_name"""
    )
    if stock_df.empty:
        st.info("No verified stock balances yet. Add an outpost, create its item catalogue, then enter an opening balance and verify it.")
    else:
        def stock_status(row):
            threshold = row["Reorder_Level"]
            if pd.notna(threshold) and row["Balance"] <= threshold:
                return "REORDER"
            return "OK"
        stock_df["Status"] = stock_df.apply(stock_status, axis=1)
        st.dataframe(stock_df, width="stretch", hide_index=True)
        reorder_df = stock_df[stock_df["Status"] == "REORDER"]
        if not reorder_df.empty:
            st.warning(f"{len(reorder_df)} stock line(s) are at or below their configured reorder level.")

    st.markdown("### Recent stock ledger")
    recent_df = fetch_df(
        """SELECT t.occurred_at_utc AS Recorded_UTC, o.outpost_name AS Outpost,
                  i.item_name AS Item, t.transaction_type AS Type,
                  t.quantity_delta AS Quantity_Delta, t.unit_of_measure AS Unit,
                  t.verification_status AS Status, t.reported_by AS Reported_By
           FROM stock_transactions t
           JOIN outposts o ON o.outpost_id = t.outpost_id
           JOIN inventory_items i ON i.item_id = t.item_id
           ORDER BY t.occurred_at_utc DESC LIMIT 25"""
    )
    if recent_df.empty:
        st.caption("No stock transactions have been recorded.")
    else:
        st.dataframe(recent_df, width="stretch", hide_index=True)

with tab_outposts:
    st.markdown("### Register an outpost")
    st.caption("Use only authorised, verified facility records. Coordinates are deliberately not collected in this prototype.")
    states = fetch_df("SELECT state_code, state_name FROM regions ORDER BY state_name")
    with st.form("new_outpost_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            outpost_id = st.text_input("Outpost ID", placeholder="e.g. OP-ASSAM-001")
            outpost_name = st.text_input("Outpost name")
            state_name = st.selectbox("State", states["state_name"].tolist())
        with col2:
            area = st.text_input("District / general area (optional)")
            location_reference = st.text_input("General location reference (optional)")
            responsible_role = st.text_input("Responsible role (optional)")
        submitted = st.form_submit_button("Save outpost", type="primary")
        if submitted:
            if not outpost_id.strip() or not outpost_name.strip():
                st.error("Outpost ID and outpost name are required.")
            else:
                state_code = states.loc[states["state_name"] == state_name, "state_code"].iloc[0]
                try:
                    with connect() as conn:
                        conn.execute(
                            """INSERT INTO outposts
                            (outpost_id, outpost_name, state_code, district_or_area,
                             location_reference, coordinate_classification,
                             data_classification, responsible_role, is_active, created_at_utc)
                            VALUES (?, ?, ?, ?, ?, 'NOT_PROVIDED', 'RESTRICTED', ?, 1, ?)""",
                            (outpost_id.strip(), outpost_name.strip(), state_code,
                             area.strip() or None, location_reference.strip() or None,
                             responsible_role.strip() or None, utc_now()),
                        )
                        record_audit(conn, "CREATE", "OUTPOST", outpost_id.strip(), "{}")
                    st.success("Outpost registered.")
                    st.rerun()
                except sqlite3.IntegrityError as exc:
                    st.error(f"Could not save outpost. Check that the ID is unique and the state is valid. Details: {exc}")

    outposts_df = fetch_df(
        """SELECT o.outpost_id AS ID, o.outpost_name AS Outpost,
                  r.state_name AS State, o.district_or_area AS Area,
                  o.coordinate_classification AS Coordinate_Status,
                  o.data_classification AS Data_Classification,
                  o.is_active AS Active
           FROM outposts o JOIN regions r ON r.state_code = o.state_code
           ORDER BY r.state_name, o.outpost_name"""
    )
    st.markdown("### Registered outposts")
    if outposts_df.empty:
        st.info("No outposts registered. The eight state references are ready; no facility records have been invented.")
    else:
        st.dataframe(outposts_df, width="stretch", hide_index=True)

with tab_items:
    st.markdown("### Create an inventory item")
    categories = fetch_df("SELECT category_id, category_name FROM inventory_categories ORDER BY category_name")
    with st.form("new_item_form", clear_on_submit=True):
        col1, col2 = st.columns(2)
        with col1:
            item_name = st.text_input("Item name", placeholder="e.g. Rice")
            category_name = st.selectbox("Category", categories["category_name"].tolist())
            unit = st.selectbox("Unit of measure", ["kg", "litre", "pack", "tablet", "bottle", "box", "unit", "piece"])
        with col2:
            description = st.text_input("Description (optional)")
            expiry_required = st.checkbox("Expiry tracking required")
            set_reorder = st.checkbox("Set a reorder level")
            reorder_level = st.number_input("Reorder level", min_value=0.0, value=0.0, step=1.0, disabled=not set_reorder)
        item_submitted = st.form_submit_button("Save item", type="primary")
        if item_submitted:
            if not item_name.strip():
                st.error("Item name is required.")
            else:
                category_id = categories.loc[categories["category_name"] == category_name, "category_id"].iloc[0]
                item_id = "ITM-" + uuid.uuid4().hex[:10].upper()
                try:
                    with connect() as conn:
                        conn.execute(
                            """INSERT INTO inventory_items
                            (item_id, item_name, category_id, unit_of_measure, description,
                             expiry_tracking_required, default_reorder_level, is_active)
                            VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
                            (item_id, item_name.strip(), category_id, unit,
                             description.strip() or None, int(expiry_required),
                             reorder_level if set_reorder else None),
                        )
                        record_audit(conn, "CREATE", "INVENTORY_ITEM", item_id, "{}")
                    st.success(f"Item saved. Reference: {item_id}")
                    st.rerun()
                except sqlite3.IntegrityError as exc:
                    st.error(f"Could not save item. This item/category/unit combination may already exist. Details: {exc}")

    items_df = fetch_df(
        """SELECT i.item_id AS ID, i.item_name AS Item, c.category_name AS Category,
                  i.unit_of_measure AS Unit, i.default_reorder_level AS Reorder_Level,
                  i.expiry_tracking_required AS Expiry_Tracking, i.is_active AS Active
           FROM inventory_items i JOIN inventory_categories c ON c.category_id = i.category_id
           ORDER BY c.category_name, i.item_name"""
    )
    st.markdown("### Item catalogue")
    if items_df.empty:
        st.info("No inventory items created yet.")
    else:
        st.dataframe(items_df, width="stretch", hide_index=True)

with tab_entry:
    st.markdown("### Record a stock transaction")
    st.caption("New entries are saved as PENDING. They affect the verified balance only after review.")
    outposts = fetch_df("SELECT outpost_id, outpost_name FROM outposts WHERE is_active = 1 ORDER BY outpost_name")
    items = fetch_df("SELECT item_id, item_name, unit_of_measure FROM inventory_items WHERE is_active = 1 ORDER BY item_name")
    if outposts.empty or items.empty:
        st.info("First register at least one outpost and create at least one inventory item.")
    else:
        tx_types = {
            "Opening balance": "OPENING_BALANCE",
            "Receipt": "RECEIPT",
            "Consumption / issue": "CONSUMPTION",
            "Adjustment increase": "ADJUSTMENT_IN",
            "Adjustment decrease": "ADJUSTMENT_OUT",
            "Wastage": "WASTAGE",
            "Expiry write-off": "EXPIRY_WRITE_OFF",
        }
        with st.form("stock_entry_form", clear_on_submit=True):
            outpost_labels = {f"{r.outpost_name} ({r.outpost_id})": r.outpost_id for r in outposts.itertuples()}
            item_labels = {f"{r.item_name} ({r.unit_of_measure})": (r.item_id, r.unit_of_measure) for r in items.itertuples()}
            selected_outpost = st.selectbox("Outpost", list(outpost_labels))
            selected_item = st.selectbox("Item", list(item_labels))
            transaction_label = st.selectbox("Transaction type", list(tx_types))
            quantity = st.number_input("Quantity", min_value=0.001, value=1.0, step=1.0)
            reporter = st.text_input("Reported by", placeholder="Name or authorised role")
            source_system = st.text_input("Source / reference (optional)")
            note = st.text_area("Notes (optional)", height=70)
            save_tx = st.form_submit_button("Submit for verification", type="primary")
            if save_tx:
                if not reporter.strip():
                    st.error("Reporter is required.")
                else:
                    outpost_key = outpost_labels[selected_outpost]
                    item_key, item_unit = item_labels[selected_item]
                    tx_type = tx_types[transaction_label]
                    sign = 1 if tx_type in {"OPENING_BALANCE", "RECEIPT", "ADJUSTMENT_IN"} else -1
                    quantity_delta = float(quantity) * sign
                    tx_id = "TX-" + uuid.uuid4().hex[:12].upper()
                    try:
                        with connect() as conn:
                            conn.execute(
                                """INSERT INTO stock_transactions
                                (transaction_id, occurred_at_utc, outpost_id, item_id,
                                 transaction_type, quantity_delta, unit_of_measure,
                                 reported_by, verification_status, source_system, notes)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)""",
                                (tx_id, utc_now(), outpost_key, item_key, tx_type,
                                 quantity_delta, item_unit, reporter.strip(),
                                 source_system.strip() or None, note.strip() or None),
                            )
                            record_audit(conn, "CREATE", "STOCK_TRANSACTION", tx_id, "{}")
                        st.success(f"Transaction submitted for verification. Reference: {tx_id}")
                        st.rerun()
                    except sqlite3.IntegrityError as exc:
                        st.error(f"Could not save transaction: {exc}")

with tab_review:
    st.markdown("### Review pending transactions")
    st.caption("Local prototype review only. Formal role-based approval and authenticated audit controls are not yet enabled.")
    pending_df = fetch_df(
        """SELECT t.transaction_id AS ID, t.occurred_at_utc AS Recorded_UTC,
                  o.outpost_name AS Outpost, i.item_name AS Item,
                  t.transaction_type AS Type, t.quantity_delta AS Quantity_Delta,
                  t.unit_of_measure AS Unit, t.reported_by AS Reporter
           FROM stock_transactions t
           JOIN outposts o ON o.outpost_id = t.outpost_id
           JOIN inventory_items i ON i.item_id = t.item_id
           WHERE t.verification_status = 'PENDING'
           ORDER BY t.occurred_at_utc"""
    )
    if pending_df.empty:
        st.info("There are no pending transactions.")
    else:
        st.dataframe(pending_df, width="stretch", hide_index=True)
        choice = st.selectbox("Select transaction to review", pending_df["ID"].tolist())
        decision = st.radio("Decision", ["VERIFIED", "REJECTED"], horizontal=True)
        if st.button("Apply review decision", type="primary"):
            with connect() as conn:
                row = conn.execute(
                    """SELECT outpost_id, item_id, quantity_delta, unit_of_measure
                       FROM stock_transactions WHERE transaction_id = ? AND verification_status = 'PENDING'""",
                    (choice,),
                ).fetchone()
                if row is None:
                    st.error("This transaction is no longer pending. Refresh and try again.")
                else:
                    outpost_key, item_key, delta, unit_value = row
                    if decision == "VERIFIED" and delta < 0:
                        current = conn.execute(
                            """SELECT COALESCE(SUM(quantity_delta), 0)
                               FROM stock_transactions
                               WHERE outpost_id = ? AND item_id = ? AND unit_of_measure = ?
                                 AND verification_status = 'VERIFIED'""",
                            (outpost_key, item_key, unit_value),
                        ).fetchone()[0]
                        if current + delta < -0.000001:
                            st.error(f"Cannot verify: available verified balance is {current:g} {unit_value}; this entry would make stock negative.")
                            st.stop()
                    conn.execute(
                        "UPDATE stock_transactions SET verification_status = ? WHERE transaction_id = ?",
                        (decision, choice),
                    )
                    record_audit(conn, "REVIEW_" + decision, "STOCK_TRANSACTION", choice, "{}")
                    st.success(f"Transaction {choice} marked {decision}.")
                    st.rerun()


REGIONAL_CITIES = [
    ("Arunachal Pradesh", "Itanagar"),
    ("Assam", "Dispur"),
    ("Manipur", "Imphal"),
    ("Meghalaya", "Shillong"),
    ("Mizoram", "Aizawl"),
    ("Nagaland", "Kohima"),
    ("Tripura", "Agartala"),
    ("Sikkim", "Gangtok"),
]

WMO_DESCRIPTIONS = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle",
    53: "Moderate drizzle", 55: "Dense drizzle", 56: "Light freezing drizzle",
    57: "Dense freezing drizzle", 61: "Slight rain", 63: "Moderate rain",
    65: "Heavy rain", 66: "Light freezing rain", 67: "Heavy freezing rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Slight rain showers", 81: "Moderate rain showers",
    82: "Violent rain showers", 85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}


@st.cache_data(ttl=86400, show_spinner=False)
def geocode_reference_city(city: str, state: str) -> dict:
    response = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": f"{city}, {state}", "count": 10, "language": "en", "countryCode": "IN"},
        timeout=15,
    )
    response.raise_for_status()
    results = response.json().get("results") or []
    expected = state.casefold()
    matches = [
        place for place in results
        if place.get("country_code") == "IN"
        and expected in str(place.get("admin1", "")).casefold()
    ]
    if not matches:
        raise ValueError(f"Could not verify {city} within {state} from the geocoding response.")
    selected = max(matches, key=lambda place: int(place.get("population") or 0))
    return {
        "state": state,
        "city": city,
        "latitude": float(selected["latitude"]),
        "longitude": float(selected["longitude"]),
        "geocoder_name": selected.get("name", city),
        "admin1": selected.get("admin1", state),
        "timezone": selected.get("timezone", "Asia/Kolkata"),
    }


@st.cache_data(ttl=900, show_spinner=False)
def fetch_regional_weather(location_rows: list[dict]) -> tuple[list[dict], list[str]]:
    if not location_rows:
        return [], []
    params = {
        "latitude": ",".join(str(row["latitude"]) for row in location_rows),
        "longitude": ",".join(str(row["longitude"]) for row in location_rows),
        "current": "temperature_2m,relative_humidity_2m,precipitation,rain,weather_code,wind_speed_10m",
        "hourly": "temperature_2m,precipitation_probability",
        "forecast_days": 1,
        "timezone": "auto",
    }
    response = requests.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=25)
    response.raise_for_status()
    payload = response.json()
    payloads = payload if isinstance(payload, list) else [payload]
    rows = []
    errors = []
    for index, location in enumerate(location_rows):
        if index >= len(payloads):
            errors.append(f"No weather response was returned for {location['city']}.")
            continue
        item = payloads[index]
        current = item.get("current") or {}
        hourly = item.get("hourly") or {}
        code = current.get("weather_code")
        rows.append({
            "State": location["state"],
            "Reference city": location["city"],
            "Latitude": location["latitude"],
            "Longitude": location["longitude"],
            "Temperature (°C)": current.get("temperature_2m"),
            "Humidity (%)": current.get("relative_humidity_2m"),
            "Precipitation (mm)": current.get("precipitation"),
            "Wind (km/h)": current.get("wind_speed_10m"),
            "Conditions": WMO_DESCRIPTIONS.get(code, f"WMO code {code}" if code is not None else "Unavailable"),
            "Model time": current.get("time", "Unavailable"),
            "Timezone": item.get("timezone", location.get("timezone", "Asia/Kolkata")),
            "Hourly": hourly,
        })
    return rows, errors


with tab_map:
    st.markdown("### Northeast India · regional weather reference map")
    st.caption("Public city reference points for all eight Northeast states. These are not outpost locations or facility coordinates.")
    st.info(
        "Weather values are model-derived current conditions from Open-Meteo, not direct readings from a local weather station "
        "and not official emergency alerts. Use official IMD / state authority warnings for safety-critical decisions."
    )
    refresh_col, source_col = st.columns([1, 3])
    with refresh_col:
        if st.button("Refresh public weather", type="primary", key="refresh_regional_weather"):
            st.cache_data.clear()
            st.rerun()
    with source_col:
        st.caption("Location resolution: Open-Meteo Geocoding / GeoNames · Weather: Open-Meteo forecast model · Cache: 15 minutes")

    resolved_locations = []
    geocode_errors = []
    with st.spinner("Resolving the eight public city reference points…"):
        for state, city in REGIONAL_CITIES:
            try:
                resolved_locations.append(geocode_reference_city(city, state))
            except Exception as exc:
                geocode_errors.append(f"{state} ({city}): {exc}")

    weather_rows = []
    weather_errors = []
    if resolved_locations:
        try:
            with st.spinner("Retrieving regional weather data…"):
                weather_rows, weather_errors = fetch_regional_weather(resolved_locations)
        except Exception as exc:
            weather_errors.append(f"Weather service unavailable: {exc}")

    if weather_rows:
        weather_df = pd.DataFrame(weather_rows)
        available_count = int(weather_df["Temperature (°C)"].notna().sum())
        metric1, metric2, metric3 = st.columns(3)
        metric1.metric("State reference points", f"{len(weather_rows)} / 8")
        metric2.metric("Temperature values returned", f"{available_count} / 8")
        metric3.metric("Weather feed", "CONNECTED")

        map_frame = weather_df[["Latitude", "Longitude"]].dropna()
        if not map_frame.empty:
            st.map(
                map_frame,
                latitude="Latitude",
                longitude="Longitude",
                color="#D94B55",
                size=14000,
                zoom=5,
                width="stretch",
                height=520,
                alt="Public weather reference cities in Northeast India",
            )
        else:
            st.warning("Coordinates were resolved but no map points are available.")

        display_columns = [
            "State", "Reference city", "Conditions", "Temperature (°C)",
            "Humidity (%)", "Precipitation (mm)", "Wind (km/h)", "Model time", "Timezone"
        ]
        st.markdown("#### Current model conditions by reference city")
        st.dataframe(weather_df[display_columns], width="stretch", hide_index=True)

        city_options = [f"{row['Reference city']} — {row['State']}" for row in weather_rows]
        selected_label = st.selectbox("View 24-hour reference forecast", city_options, key="regional_forecast_city")
        selected_index = city_options.index(selected_label)
        selected_weather = weather_rows[selected_index]
        hourly_data = selected_weather.get("Hourly") or {}
        hour_times = hourly_data.get("time") or []
        temperatures = hourly_data.get("temperature_2m") or []
        probabilities = hourly_data.get("precipitation_probability") or []
        if hour_times and temperatures:
            chart_data = pd.DataFrame({"Time": hour_times, "Temperature (°C)": temperatures})
            st.line_chart(chart_data.set_index("Time"), height=250)
            if probabilities:
                rain_data = pd.DataFrame({"Time": hour_times, "Precipitation probability (%)": probabilities})
                st.line_chart(rain_data.set_index("Time"), height=180)
        else:
            st.caption("Hourly forecast data was not returned for this reference city.")

        st.caption("Coordinates mark geocoded city reference points only. Map markers do not represent facilities, roads, convoys or GPS trackers.")
    else:
        st.error("The regional weather layer could not retrieve any data. The map is unavailable until the public services respond.")

    for error in geocode_errors + weather_errors:
        st.warning(error)

    st.markdown("Source: [Weather data by Open-Meteo](https://open-meteo.com/) · [Geocoding documentation](https://open-meteo.com/en/docs/geocoding-api)")

    st.markdown("### Other platform modules")
    module_status = pd.DataFrame([
        {"Module": "Inventory ledger", "Status": "LOCAL PROTOTYPE"},
        {"Module": "Northeast public weather map", "Status": "IN THIS BUILD"},
        {"Module": "Official disaster alerts", "Status": "NEXT INTEGRATION"},
        {"Module": "Vehicle GPS / telematics", "Status": "REQUIRES AUTHORISED DEVICE OR API"},
        {"Module": "Resource forecasting", "Status": "REQUIRES VERIFIED HISTORY"},
        {"Module": "Multi-user cloud access", "Status": "REQUIRES SECURE SERVER AND AUTHENTICATION"},
    ])
    st.dataframe(module_status, width="stretch", hide_index=True)


with tab_vehicles:
    st.markdown("### Vehicle tracking & scenario simulator")
    st.warning(
        "PRESENTATION SIMULATION ONLY: every vehicle ID, marker position, ETA and scenario below is synthetic. "
        "No real vehicles, facilities, roads or convoy routes are represented."
    )

    mode = st.radio(
        "Tracking mode",
        ["Presentation simulation", "Live GPS feed"],
        horizontal=True,
        key="vehicle_tracking_mode",
    )

    if mode == "Live GPS feed":
        st.markdown("#### Live GPS connection")
        st.error("LIVE GPS: NOT CONNECTED")
        st.write(
            "No authorised GPS / telematics provider is configured in this prototype. "
            "The application will not invent live positions or display demo positions as live."
        )
        st.markdown(
            "To enable live tracking for an approved, non-sensitive logistics fleet, the system needs "
            "the provider's documented API, authorised device IDs, an authenticated server-side connection, "
            "and permission to display the data. Keep API keys in server secrets; do not paste credentials into this chat."
        )
        live_status = pd.DataFrame([
            {"Field": "Connection status", "Value": "NOT CONFIGURED"},
            {"Field": "GPS source", "Value": "Not supplied"},
            {"Field": "Last device update", "Value": "Unavailable"},
            {"Field": "Position freshness", "Value": "Unavailable"},
            {"Field": "Map display", "Value": "No live vehicle markers"},
        ])
        st.dataframe(live_status, width="stretch", hide_index=True)
        st.info(
            "When a supported authorised feed is connected, the map can show device-reported positions, "
            "last-update times, signal status and stale-position warnings. This prototype does not calculate "
            "or display tactical routes for military movements."
        )

    else:
        st.markdown("#### Scenario controls")
        scenario_options = [
            "Routine delivery",
            "Heavy-rain delay",
            "Access restriction — supervisor review",
            "GPS signal interruption",
            "Delayed handover",
        ]
        scenario = st.selectbox(
            "Choose a presentation scenario",
            scenario_options,
            key="vehicle_demo_scenario",
        )

        if "vehicle_demo_progress" not in st.session_state:
            st.session_state["vehicle_demo_progress"] = 0
        button_col1, button_col2, button_col3 = st.columns([1, 1, 3])
        with button_col1:
            if st.button("Advance +10 min", key="vehicle_demo_advance"):
                st.session_state["vehicle_demo_progress"] = min(100, st.session_state["vehicle_demo_progress"] + 10)
        with button_col2:
            if st.button("Reset scenario", key="vehicle_demo_reset"):
                st.session_state["vehicle_demo_progress"] = 0
        with button_col3:
            st.caption("Move the timeline or advance it in 10-minute steps for your presentation.")

        progress = st.slider(
            "Simulated scenario timeline",
            min_value=0,
            max_value=100,
            step=5,
            key="vehicle_demo_progress",
            help="This changes only fictional demo state. It is not a live clock or vehicle feed.",
        )

        refs = globals().get("resolved_locations", [])
        if not refs:
            st.error("Public city reference coordinates are unavailable, so the demo map cannot be rendered right now.")
            st.caption("The scenario status table can still be reviewed below once reference coordinates are available.")
        else:
            vehicle_specs = [
                {"Vehicle ID": "DEMO-VEH-01", "ref_index": 0, "purpose": "Food supply (fictional)"},
                {"Vehicle ID": "DEMO-VEH-02", "ref_index": min(3, len(refs)-1), "purpose": "Water supply (fictional)"},
                {"Vehicle ID": "DEMO-VEH-03", "ref_index": min(6, len(refs)-1), "purpose": "Medical supply (fictional)"},
            ]
            import math
            demo_rows = []
            for idx, spec in enumerate(vehicle_specs):
                ref = refs[spec["ref_index"]]
                phase = (progress / 100.0) * (2.0 * math.pi) + idx * (2.0 * math.pi / 3.0)
                demo_lat = float(ref["latitude"]) + 0.035 * math.sin(phase)
                demo_lon = float(ref["longitude"]) + 0.045 * math.cos(phase)

                status = "ON SCHEDULE · SIMULATED"
                eta = "DEMO ETA: 30 min"
                freshness = "SIMULATED"
                if scenario == "Heavy-rain delay" and idx == 1 and progress >= 25:
                    status = "WEATHER HOLD · SIMULATED"
                    eta = "DEMO ETA: +45 min"
                elif scenario == "Access restriction — supervisor review" and idx == 0 and progress >= 20:
                    status = "REROUTE REVIEW · APPROVAL REQUIRED"
                    eta = "DEMO ETA: UNDER REVIEW"
                elif scenario == "GPS signal interruption" and idx == 2 and progress >= 40:
                    status = "SIGNAL LOST · LAST DEMO POINT"
                    eta = "DEMO ETA: UNAVAILABLE"
                    freshness = "STALE DEMO POSITION"
                elif scenario == "Delayed handover" and idx == 1 and progress >= 60:
                    status = "HANDOVER DELAYED · SIMULATED"
                    eta = "DEMO ETA: +60 min"

                demo_rows.append({
                    "Vehicle ID": spec["Vehicle ID"],
                    "Purpose": spec["purpose"],
                    "State reference": ref["state"],
                    "Public city reference": ref["city"],
                    "Latitude (SIMULATED)": demo_lat,
                    "Longitude (SIMULATED)": demo_lon,
                    "Status": status,
                    "ETA": eta,
                    "Position freshness": freshness,
                    "Data source": "SYNTHETIC PRESENTATION SCENARIO",
                })

            demo_df = pd.DataFrame(demo_rows)
            k1, k2, k3 = st.columns(3)
            k1.metric("Demo vehicles", len(demo_df))
            k2.metric("Scenario", scenario)
            k3.metric("Timeline", f"{progress}%")

            map_df = demo_df.rename(columns={
                "Latitude (SIMULATED)": "Latitude",
                "Longitude (SIMULATED)": "Longitude",
            })
            center_lat = float(map_df["Latitude"].mean())
            center_lon = float(map_df["Longitude"].mean())
            try:
                fig = px.scatter_map(
                    map_df,
                    lat="Latitude",
                    lon="Longitude",
                    color="Status",
                    hover_name="Vehicle ID",
                    hover_data={
                        "Purpose": True,
                        "State reference": True,
                        "Public city reference": True,
                        "ETA": True,
                        "Position freshness": True,
                        "Data source": True,
                        "Latitude": False,
                        "Longitude": False,
                    },
                    text="Vehicle ID",
                    zoom=4.2,
                    center={"lat": center_lat, "lon": center_lon},
                    map_style="open-street-map",
                    height=560,
                )
            except AttributeError:
                fig = px.scatter_mapbox(
                    map_df,
                    lat="Latitude",
                    lon="Longitude",
                    color="Status",
                    hover_name="Vehicle ID",
                    hover_data=["Purpose", "State reference", "Public city reference", "ETA", "Position freshness", "Data source"],
                    text="Vehicle ID",
                    zoom=4.2,
                    center={"lat": center_lat, "lon": center_lon},
                    mapbox_style="open-street-map",
                    height=560,
                )
            fig.update_traces(marker={"size": 16}, textposition="top right")
            fig.update_layout(margin={"l": 0, "r": 0, "t": 10, "b": 0}, legend_title_text="Synthetic status")
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

            st.markdown("#### Simulated vehicle status")
            st.dataframe(
                demo_df.drop(columns=["Latitude (SIMULATED)", "Longitude (SIMULATED)"]),
                width="stretch",
                hide_index=True,
            )

        st.markdown("#### Rerouting workflow — presentation-level only")
        reroute_flow = pd.DataFrame([
            {"Step": 1, "Workflow": "Disruption reported", "Demo status": "SIMULATED"},
            {"Step": 2, "Workflow": "Logistics review requested", "Demo status": "SIMULATED"},
            {"Step": 3, "Workflow": "Authorised supervisor decision", "Demo status": "PENDING / DEMO"},
            {"Step": 4, "Workflow": "ETA and delivery status updated", "Demo status": "AFTER APPROVAL / DEMO"},
        ])
        st.dataframe(reroute_flow, width="stretch", hide_index=True)

st.divider()
st.caption(f"Database: {DB_PATH}  ·  Data status: LOCAL / NOT LIVE  ·  Time displayed in UTC")