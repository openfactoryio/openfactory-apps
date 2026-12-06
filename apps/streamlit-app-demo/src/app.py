""" Demo OpenFactory Streamlit application. """

import asyncio
import math
import os
import random
from pathlib import Path
from threading import Lock
from typing import Any, NamedTuple

from prometheus_client import CollectorRegistry, Counter, Gauge, REGISTRY

from openfactory.apps import (
    OpenFactoryStreamlitApp,
    EventAttribute,
    SampleAttribute,
    ofa_method,
)
from openfactory.kafka import KSQLDBClient


# Machine simulation parameters
AMBIENT_TEMPERATURE = 20.0  # °C
DEFAULT_OPERATING_TEMPERATURE = 60.0  # °C
DEFAULT_HEATING_RATE = 8.0  # °C/s
DEFAULT_COOLING_RATE = 5.0  # °C/s
TEMPERATURE_FLUCTUATION = 5.0  # °C, maximum deviation from the setpoint
MIN_TEMPERATURE_RATE = 0.01  # °C/s, consistent with the simulation resolution
SIMULATION_INTERVAL = 1.0  # s
PARTS_PER_CYCLE = 1


class MachineState(NamedTuple):
    """
    Immutable snapshot of the simulated machine and its thermal settings.

    Attributes:
        status: Operating state (``RUNNING`` or ``STOPPED``).
        temperature: Current machine temperature in degrees Celsius.
        counter: Number of parts produced since the last counter reset.
        operating_temperature: Configured temperature setpoint in degrees Celsius.
        heating_rate: Maximum temperature increase in degrees Celsius per second.
        cooling_rate: Maximum temperature decrease in degrees Celsius per second.
    """

    status: str = "STOPPED"
    temperature: float = AMBIENT_TEMPERATURE
    counter: int = 0
    operating_temperature: float = DEFAULT_OPERATING_TEMPERATURE
    heating_rate: float = DEFAULT_HEATING_RATE
    cooling_rate: float = DEFAULT_COOLING_RATE


class DemoStreamlitApp(OpenFactoryStreamlitApp):
    """
    Simulated production machine with a Streamlit monitoring and control dashboard.

    The authoritative machine state is protected by a lock shared by the
    simulation loop, local operator controls and remote OpenFactory commands.
    OpenFactory attributes publish the machine state to the platform, while
    Prometheus metrics expose operational telemetry.

    Attributes:
        status: Event attribute publishing the machine operating state.
        temperature: Sample attribute publishing the current temperature in °C.
        counter: Sample attribute publishing the resettable production count.
        operating_temperature: Sample attribute publishing the setpoint in °C.
        heating_rate: Sample attribute publishing the heating rate in °C/s.
        cooling_rate: Sample attribute publishing the cooling rate in °C/s.
    """

    status = EventAttribute(value="STOPPED", tag="Machine.Status")
    temperature = SampleAttribute(value=AMBIENT_TEMPERATURE, tag="Machine.Temperature")
    counter = SampleAttribute(value=0, tag="Machine.Counter")
    operating_temperature = SampleAttribute(value=DEFAULT_OPERATING_TEMPERATURE, tag="Machine.OperatingTemperature")
    heating_rate = SampleAttribute(value=DEFAULT_HEATING_RATE, tag="Machine.HeatingRate")
    cooling_rate = SampleAttribute(value=DEFAULT_COOLING_RATE, tag="Machine.CoolingRate")

    def __init__(self, *args: Any, metrics_registry: CollectorRegistry = REGISTRY, **kwargs: Any) -> None:
        """
        Initialize the shared machine state, OpenFactory application and metrics.

        Args:
            *args: Positional arguments forwarded to OpenFactoryStreamlitApp.
            metrics_registry: Prometheus collector registry in which to register
                the machine metrics. Defaults to the global registry. Supply a
                separate registry to isolate additional instances in unit tests.
            **kwargs: Keyword arguments forwarded to OpenFactoryStreamlitApp.

        Note:
            Machine state and its lock are initialized before the base class
            subscribes to remote commands. Commands are rejected until machine
            initialization is complete.
        """
        # Initialize before the base class subscribes to OpenFactory commands.
        # BaseAsset.__setattr__ requires its attribute dictionaries to exist.
        object.__setattr__(self, "_machine_lock", Lock())
        object.__setattr__(self, "_machine_state", MachineState())
        object.__setattr__(self, "_machine_ready", False)
        super().__init__(*args, **kwargs)
        with self._machine_lock:
            # Each application owns its metrics. An isolated registry can be
            # supplied when constructing additional instances for unit tests.
            self._parts_produced = Counter(
                "demo_machine_parts_produced_total",
                "Total number of parts produced since application startup",
                registry=metrics_registry,
            )
            self._machine_temperature = Gauge(
                "demo_machine_temperature_celsius",
                "Current machine temperature in degrees Celsius",
                registry=metrics_registry,
            )
            self._machine_running = Gauge(
                "demo_machine_running",
                "Machine operating state (1 if running, 0 if stopped)",
                registry=metrics_registry,
            )
            self._machine_temperature.set(self._machine_state.temperature)
            self._machine_running.set(0)
            self._machine_ready = True

    def machine_snapshot(self) -> MachineState:
        """
        Read the authoritative machine state under the machine lock.

        Returns:
            MachineState: Immutable snapshot of the current machine measurements
                and thermal settings, safe to read after the lock is released.
        """
        with self._machine_lock:
            return self._machine_state

    def _ensure_machine_ready(self) -> None:
        """
        Verify that machine initialization has completed.

        Raises:
            RuntimeError: If the machine is not ready to accept commands.

        Note:
            The caller must hold the machine lock.
        """
        if not self._machine_ready:
            raise RuntimeError("Machine initialization is not complete")

    @ofa_method(description="Start the machine")
    def start_machine(self) -> None:
        """
        Start machine production and publish the running state.

        Production starts without waiting for the operating temperature to be
        reached. Calling this method while the machine is running has no effect.

        Raises:
            RuntimeError: If machine initialization is not complete.
        """
        with self._machine_lock:
            self._ensure_machine_ready()
            if self._machine_state.status != "RUNNING":
                self.status = "RUNNING"
                self._machine_state = self._machine_state._replace(status="RUNNING")
                self._machine_running.set(1)
                self.logger.info("Machine started")

    @ofa_method(description="Stop the machine")
    def stop_machine(self) -> None:
        """
        Stop machine production and publish the stopped state.

        The simulation subsequently cools the machine towards ambient
        temperature. Calling this method while the machine is stopped has no effect.

        Raises:
            RuntimeError: If machine initialization is not complete.
        """
        with self._machine_lock:
            self._ensure_machine_ready()
            if self._machine_state.status != "STOPPED":
                self.status = "STOPPED"
                self._machine_state = self._machine_state._replace(status="STOPPED")
                self._machine_running.set(0)
                self.logger.info("Machine stopped")

    @ofa_method(description="Reset the production counter")
    def reset_counter(self) -> None:
        """
        Reset the production count without changing the machine operating state.

        The cumulative Prometheus production counter is not reset.

        Raises:
            RuntimeError: If machine initialization is not complete.
        """
        with self._machine_lock:
            self._ensure_machine_ready()
            self.counter = 0
            self._machine_state = self._machine_state._replace(counter=0)
            # The Prometheus counter is cumulative and is not reset by the operator.
            self.logger.info("Production counter reset")

    @ofa_method(
        description="Set the operating temperature of the machine",
        param_description={"temperature": "Operating temperature setpoint in °C (at least 20 °C)"},
    )
    def set_operating_temperature(self, temperature: float) -> None:
        """
        Set the operating temperature without changing the current temperature.

        The new setpoint is published as an OpenFactory attribute. During
        operation, the simulation approaches the new target using the configured
        heating and cooling rates.

        Args:
            temperature: Finite temperature setpoint in degrees Celsius, greater
                than or equal to AMBIENT_TEMPERATURE.

        Raises:
            ValueError: If temperature is not finite or is below ambient temperature.
            RuntimeError: If machine initialization is not complete.
        """
        if not math.isfinite(temperature) or temperature < AMBIENT_TEMPERATURE:
            raise ValueError(f"Operating temperature must be finite and at least {AMBIENT_TEMPERATURE} °C")
        with self._machine_lock:
            self._ensure_machine_ready()
            if temperature != self._machine_state.operating_temperature:
                self.operating_temperature = temperature
                self._machine_state = self._machine_state._replace(operating_temperature=temperature)
                self.logger.info(f"Operating temperature set to {temperature} °C")

    @ofa_method(
        description="Set the heating rate of the machine",
        param_description={"rate": "Heating rate in °C/s (at least 0.01 °C/s)"},
    )
    def set_heating_rate(self, rate: float) -> None:
        """
        Set the maximum temperature increase per second.

        Publish the new heating rate as an OpenFactory attribute. The updated
        rate applies to subsequent simulation cycles.

        Args:
            rate: Finite heating rate in degrees Celsius per second, greater
                than or equal to MIN_TEMPERATURE_RATE.

        Raises:
            ValueError: If rate is not finite or is below MIN_TEMPERATURE_RATE.
            RuntimeError: If machine initialization is not complete.
        """
        if not math.isfinite(rate) or rate < MIN_TEMPERATURE_RATE:
            raise ValueError(f"Heating rate must be finite and at least {MIN_TEMPERATURE_RATE} °C/s")
        with self._machine_lock:
            self._ensure_machine_ready()
            if rate != self._machine_state.heating_rate:
                self.heating_rate = rate
                self._machine_state = self._machine_state._replace(heating_rate=rate)
                self.logger.info(f"Heating rate set to {rate} °C/s")

    @ofa_method(
        description="Set the cooling rate of the machine",
        param_description={"rate": "Cooling rate in °C/s (at least 0.01 °C/s)"},
    )
    def set_cooling_rate(self, rate: float) -> None:
        """
        Set the maximum temperature decrease per second.

        Publish the new cooling rate as an OpenFactory attribute. The updated
        rate applies to subsequent simulation cycles, including cooling after
        stopping the machine.

        Args:
            rate: Finite cooling rate in degrees Celsius per second, greater
                than or equal to MIN_TEMPERATURE_RATE.

        Raises:
            ValueError: If rate is not finite or is below MIN_TEMPERATURE_RATE.
            RuntimeError: If machine initialization is not complete.
        """
        if not math.isfinite(rate) or rate < MIN_TEMPERATURE_RATE:
            raise ValueError(f"Cooling rate must be finite and at least {MIN_TEMPERATURE_RATE} °C/s")
        with self._machine_lock:
            self._ensure_machine_ready()
            if rate != self._machine_state.cooling_rate:
                self.cooling_rate = rate
                self._machine_state = self._machine_state._replace(cooling_rate=rate)
                self.logger.info(f"Cooling rate set to {rate} °C/s")

    def _simulate_machine_step(self) -> None:
        """
        Advance the machine simulation by one configured interval.

        When running, produce parts and move the machine temperature towards
        the operating setpoint, with random fluctuations within its operating
        band. When stopped, cool towards ambient temperature without producing
        parts. Apply the configured thermal rates, publish OpenFactory attributes
        and update Prometheus metrics under the machine lock.

        Raises:
            RuntimeError: If machine initialization is not complete.
        """
        # The lock serializes a complete cycle with local and remote commands.
        # Use the machine state, not the asynchronously synchronized attributes.
        with self._machine_lock:
            self._ensure_machine_ready()
            state = self._machine_state
            temperature = state.temperature
            counter = state.counter

            if state.status == "RUNNING":
                # Approach the setpoint, then fluctuate within its operating band.
                lower = max(AMBIENT_TEMPERATURE, state.operating_temperature - TEMPERATURE_FLUCTUATION)
                upper = state.operating_temperature + TEMPERATURE_FLUCTUATION
                if lower <= temperature <= upper:
                    target = random.uniform(lower, upper)
                else:
                    target = state.operating_temperature

                # Production starts immediately, even during heating.
                counter += PARTS_PER_CYCLE
                self.counter = counter
            else:
                # Cool down towards ambient temperature when stopped.
                target = AMBIENT_TEMPERATURE

            # Apply the configured rates, including when the setpoint is changed
            # while running. Never overshoot the target or cool below ambient.
            if target > temperature:
                temperature = min(target, temperature + state.heating_rate * SIMULATION_INTERVAL)
            else:
                temperature = max(target, temperature - state.cooling_rate * SIMULATION_INTERVAL)

            temperature = round(temperature, 2)
            self.temperature = temperature
            self._machine_state = state._replace(temperature=temperature, counter=counter)

            # Update metrics from the same authoritative machine state.
            self._machine_temperature.set(temperature)
            if state.status == "RUNNING":
                self._parts_produced.inc(PARTS_PER_CYCLE)

    async def async_main_loop(self) -> None:
        """
        Run the machine simulation independently of browser sessions.

        Execute one simulation cycle followed by an asynchronous sleep of
        SIMULATION_INTERVAL seconds until the loop is cancelled or an error
        occurs. Log the end of the simulation when leaving the loop.
        """
        self.logger.info("Machine simulation started")
        try:
            while True:
                self._simulate_machine_step()
                await asyncio.sleep(SIMULATION_INTERVAL)
        finally:
            self.logger.info("Machine simulation stopped")


# Initialized in the main thread before the Streamlit server starts.
_app: DemoStreamlitApp | None = None


def create_app() -> DemoStreamlitApp:
    """
    Create the application using the deployment environment configuration.

    Read the Kafka broker, ksqlDB URL and logging level from the environment.
    Resolve the Streamlit script relative to this module, independently of the
    current working directory.

    Returns:
        DemoStreamlitApp: Initialized application, not yet running.

    Note:
        Call this function from the main thread because OpenFactory registers
        process signal handlers during initialization.
    """
    return DemoStreamlitApp(
        ksqlClient=KSQLDBClient(os.getenv("KSQLDB_URL", "http://localhost:8088")),
        bootstrap_servers=os.getenv("KAFKA_BROKER", "localhost:9092"),
        script_path=Path(__file__).with_name("dashboard.py"),
        loglevel=os.getenv("LOG_LEVEL", "INFO"),
    )


def get_app() -> DemoStreamlitApp:
    """
    Retrieve the shared application instance initialized by main().

    This function never creates an application. All browser sessions access the
    same machine instance, without opening new connections or registering new
    metrics during Streamlit script reruns.

    Returns:
        DemoStreamlitApp: The existing shared application instance.

    Raises:
        RuntimeError: If the application has not been initialized.
    """
    if _app is None:
        raise RuntimeError("OpenFactory application has not been initialized")
    return _app


def main() -> None:
    """
    Initialize and start the shared OpenFactory application.

    Create the instance in the main thread and make it available to the
    dashboard before starting the Streamlit server. Enable Prometheus metrics
    before handing control to the OpenFactory runtime, which manages the
    asynchronous machine simulation and application shutdown.
    """
    global _app
    _app = create_app()
    _app.expose_metrics()
    _app.run()
