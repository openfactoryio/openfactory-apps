""" Streamlit dashboard for the OpenFactory demo application. """

from collections.abc import Callable
from datetime import datetime, timezone
from time import monotonic

import streamlit as st

from app import (
    DemoStreamlitApp,
    get_app,
    MachineState,
    AMBIENT_TEMPERATURE,
    DEFAULT_OPERATING_TEMPERATURE,
    DEFAULT_HEATING_RATE,
    DEFAULT_COOLING_RATE,
    MIN_TEMPERATURE_RATE,
    SIMULATION_INTERVAL,
    PARTS_PER_CYCLE,
)


# Dashboard configuration
REFRESH_INTERVAL = 1.0  # s
HISTORY_LENGTH = 60


def record_measurements(state: MachineState) -> list[dict[str, datetime | float | int]]:
    """
    Record a machine snapshot in the current browser session's history.

    Retain at most HISTORY_LENGTH measurements. Replace the most recent sample
    if the function is called again within the same refresh interval, preventing
    widget interactions from creating additional samples.

    Args:
        state: Consistent snapshot of machine measurements and thermal settings.

    Returns:
        list[dict[str, datetime | float | int]]: Session history containing UTC
            timestamps, actual and operating temperatures in °C, and production
            counts, ordered from oldest to newest.
    """
    history = st.session_state.setdefault("machine_history", [])
    sample_interval = int(monotonic() / REFRESH_INTERVAL)
    measurement = {
        "Time": datetime.now(timezone.utc),
        "Actual temperature": state.temperature,
        "Operating temperature": state.operating_temperature,
        "Parts produced": state.counter,
    }

    # A button click or a full rerun must not add extra samples in the same second.
    if history and st.session_state.get("last_sample_interval") == sample_interval:
        history[-1] = measurement
    else:
        history.append(measurement)
        del history[:-HISTORY_LENGTH]

    st.session_state.last_sample_interval = sample_interval
    return history


@st.fragment(run_every=REFRESH_INTERVAL)
def machine_monitoring(app: DemoStreamlitApp) -> None:
    """
    Render live machine measurements, operator controls and historical trends.

    Refresh the fragment at REFRESH_INTERVAL seconds using a consistent machine
    snapshot. Invoke OpenFactory methods from the operator controls and retain
    chart data in the current browser session.

    Args:
        app: Shared OpenFactory machine application.
    """
    state = app.machine_snapshot()
    running = state.status == "RUNNING"
    production_rate = 60 * PARTS_PER_CYCLE / SIMULATION_INTERVAL if running else 0

    st.subheader("Machine overview")
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Machine status", state.status)
    col2.metric("Temperature", f"{state.temperature:.1f} °C")
    col3.metric("Parts produced", state.counter)
    col4.metric("Nominal production rate", f"{production_rate:g} parts/min")

    st.caption(f"Operating temperature: {state.operating_temperature:.2f} °C")

    st.subheader("Operator controls")
    col1, col2, col3 = st.columns(3)
    col1.button(
        "▶ Start machine",
        key="start_machine",
        on_click=app.start_machine,
        disabled=running,
        width="stretch",
        type="primary",
    )
    col2.button(
        "■ Stop machine",
        key="stop_machine",
        on_click=app.stop_machine,
        disabled=not running,
        width="stretch",
    )
    col3.button(
        "Reset counter",
        key="reset_counter",
        on_click=app.reset_counter,
        width="stretch",
    )

    st.divider()

    history = record_measurements(state)
    temperature_col, production_col = st.columns([2, 1])

    with temperature_col:
        st.subheader("Temperature trend")
        st.line_chart(
            history,
            x="Time",
            y=["Actual temperature", "Operating temperature"],
            x_label="Time",
            y_label="Temperature (°C)",
            color=["#E07B39", "#26865B"],
            height=300,
        )

    with production_col:
        st.subheader("Production trend")
        st.line_chart(
            history,
            x="Time",
            y="Parts produced",
            x_label="Time",
            y_label="Parts",
            height=300,
        )

    st.caption(f"Last {HISTORY_LENGTH} samples · Recorded during this browser session")


@st.fragment(run_every=REFRESH_INTERVAL)
def current_settings(app: DemoStreamlitApp) -> None:
    """
    Display the currently applied thermal settings.

    Refresh the fragment at REFRESH_INTERVAL seconds so that changes made
    locally or through remote OpenFactory commands become visible without
    overwriting the operator's draft input values.

    Args:
        app: Shared OpenFactory machine application.
    """
    state = app.machine_snapshot()
    col1, col2, col3 = st.columns(3)
    col1.metric("Operating temperature", f"{state.operating_temperature:.2f} °C")
    col2.metric("Heating rate", f"{state.heating_rate:.2f} °C/s")
    col3.metric("Cooling rate", f"{state.cooling_rate:.2f} °C/s")


def load_current_settings(app: DemoStreamlitApp) -> None:
    """
    Load the current machine settings into the session's input fields.

    This widget callback updates the draft values only. The machine configuration
    remains unchanged until an operator submits the corresponding setting form.

    Args:
        app: Shared OpenFactory machine application.
    """
    state = app.machine_snapshot()
    st.session_state.operating_temperature_input = state.operating_temperature
    st.session_state.heating_rate_input = state.heating_rate
    st.session_state.cooling_rate_input = state.cooling_rate


def load_default_settings() -> None:
    """
    Load the default machine settings into the session's input fields.

    This widget callback updates the draft values only. The machine configuration
    remains unchanged until an operator submits the corresponding setting form.
    """
    st.session_state.operating_temperature_input = DEFAULT_OPERATING_TEMPERATURE
    st.session_state.heating_rate_input = DEFAULT_HEATING_RATE
    st.session_state.cooling_rate_input = DEFAULT_COOLING_RATE


def setting_form(
        label: str,
        unit: str,
        key: str,
        minimum: float,
        step: float,
        setter: Callable[[float], None],
) -> None:
    """
    Render a form for updating a single machine parameter.

    Invoke the supplied OpenFactory method only when the form is submitted.
    Display a success message or a validation error returned by the method.

    Args:
        label: Human-readable name of the machine parameter.
        unit: Engineering unit displayed alongside the numeric input.
        key: Unique Streamlit widget key identifying the draft input value.
        minimum: Minimum permitted numeric input value.
        step: Increment used by the numeric input control.
        setter: OpenFactory method accepting the new parameter value as a float.
    """
    with st.form(f"{key}_form"):
        value = st.number_input(
            f"{label} ({unit})",
            min_value=minimum,
            step=step,
            format="%.2f",
            key=key,
        )
        submitted = st.form_submit_button(
            f"Apply {label.lower()}",
            width="stretch",
        )

    if submitted:
        try:
            setter(value)
        except ValueError as error:
            st.error(str(error))
        else:
            st.success(f"{label} updated to {value:.2f} {unit}.")


def machine_settings(app: DemoStreamlitApp) -> None:
    """
    Render live thermal settings and independent configuration forms.

    Initialize draft input values once per browser session, preserving unfinished
    edits during live updates. Provide controls to load current or default
    settings without applying them to the machine.

    Args:
        app: Shared OpenFactory machine application.
    """
    st.subheader("Current machine settings")
    current_settings(app)
    st.caption("Live settings reflect changes made locally or through OpenFactory commands.")
    st.divider()

    st.subheader("Thermal configuration")
    st.write("Adjust the operating temperature and thermal rates without interrupting production.")

    # Initialize the drafts once per browser session. Live monitoring must not
    # overwrite an operator's unsubmitted settings.
    state = app.machine_snapshot()
    st.session_state.setdefault("operating_temperature_input", state.operating_temperature)
    st.session_state.setdefault("heating_rate_input", state.heating_rate)
    st.session_state.setdefault("cooling_rate_input", state.cooling_rate)

    col1, col2, col3 = st.columns(3)
    with col1:
        setting_form(
            "Operating temperature", "°C", "operating_temperature_input",
            AMBIENT_TEMPERATURE, 1.0, app.set_operating_temperature,
        )
    with col2:
        setting_form(
            "Heating rate", "°C/s", "heating_rate_input",
            MIN_TEMPERATURE_RATE, 0.5, app.set_heating_rate,
        )
    with col3:
        setting_form(
            "Cooling rate", "°C/s", "cooling_rate_input",
            MIN_TEMPERATURE_RATE, 0.5, app.set_cooling_rate,
        )

    col1, col2 = st.columns(2)
    col1.button(
        "Load current settings",
        key="load_current_settings",
        on_click=load_current_settings,
        args=(app,),
        width="stretch",
    )
    col2.button(
        "Load default settings",
        key="load_default_settings",
        on_click=load_default_settings,
        width="stretch",
    )
    st.caption("Loading values only changes the input fields. Apply each setting to update the machine.")

    st.divider()
    st.subheader("Simulation parameters")
    col1, col2 = st.columns(2)
    col1.metric("Ambient temperature", f"{AMBIENT_TEMPERATURE:g} °C")
    col2.metric("Simulation interval", f"{SIMULATION_INTERVAL:g} s")


def render_dashboard(app: DemoStreamlitApp) -> None:
    """
    Render the machine dashboard using the existing shared application.

    Configure the page, render the monitoring and settings tabs, and display
    the application metadata. Keeping rendering in this function allows the
    dashboard helpers to be imported independently of a Streamlit session.

    Args:
        app: Shared OpenFactory machine application.
    """
    st.set_page_config(
        page_title="OpenFactory Machine Monitoring",
        page_icon="🏭",
        layout="wide",
    )

    st.title("🏭 Machine Monitoring & Control")
    st.caption("Simulated production machine · Powered by OpenFactory")

    monitoring_tab, settings_tab = st.tabs(["Monitoring & Control", "Machine Settings"])

    with monitoring_tab:
        machine_monitoring(app)

    with settings_tab:
        machine_settings(app)

    # Application metadata
    with st.sidebar:
        st.header("Application information")

        st.write("**Asset UUID**")
        st.write(app.asset_uuid)

        st.write("**Application version**")
        st.write(app.application_version.value)

        st.write("**Manufacturer**")
        st.write(app.application_manufacturer.value)

        st.write("**License**")
        st.write(app.application_license.value)

        st.write("**OpenFactory version**")
        st.write(app.openfactory_version.value)


if __name__ == "__main__":
    render_dashboard(get_app())
