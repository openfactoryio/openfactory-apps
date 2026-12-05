""" Unit tests for the Streamlit demo application's Prometheus metrics. """

from unittest import TestCase
from unittest.mock import patch

from prometheus_client import CollectorRegistry

from ._support import create_test_app, demo_app


PARTS_METRIC = "demo_machine_parts_produced_total"
TEMPERATURE_METRIC = "demo_machine_temperature_celsius"
RUNNING_METRIC = "demo_machine_running"


class TestMachineMetrics(TestCase):
    """ Verify the application's metrics through the public collector registry. """

    def setUp(self) -> None:
        """ Create a machine with a fresh registry accessible to the tests. """
        self.registry = CollectorRegistry()
        self.app = create_test_app(self, metrics_registry=self.registry)

    def assert_metrics(self, parts: float, temperature: float, running: float) -> None:
        """
        Verify the three exported machine metric samples.

        Args:
            parts: Expected cumulative production count since startup.
            temperature: Expected current temperature in degrees Celsius.
            running: Expected operating state (1 if running, 0 if stopped).
        """
        for name, expected in (
            (PARTS_METRIC, parts),
            (TEMPERATURE_METRIC, temperature),
            (RUNNING_METRIC, running),
        ):
            self.assertEqual(
                self.registry.get_sample_value(name),
                expected,
                msg=f"Unexpected value for metric {name}",
            )

    def test_initial_metric_values(self) -> None:
        """ All three samples are registered and initialized before production. """
        self.assert_metrics(parts=0, temperature=20.0, running=0)

    def test_metric_types(self) -> None:
        """ Production is a counter; temperature and operating state are gauges. """
        families = {family.name: family.type for family in self.registry.collect()}
        # The counter family omits the _total suffix used by its sample.
        self.assertEqual(families.get("demo_machine_parts_produced"), "counter")
        self.assertEqual(families.get(TEMPERATURE_METRIC), "gauge")
        self.assertEqual(families.get(RUNNING_METRIC), "gauge")

    def test_running_gauge_transitions(self) -> None:
        """ Start and stop update the gauge immediately and remain idempotent. """
        self.app.start_machine()
        self.assert_metrics(parts=0, temperature=20.0, running=1)
        self.app.start_machine()
        self.assert_metrics(parts=0, temperature=20.0, running=1)
        self.app.stop_machine()
        self.assert_metrics(parts=0, temperature=20.0, running=0)
        self.app.stop_machine()
        self.assert_metrics(parts=0, temperature=20.0, running=0)

    def test_counter_increments_only_during_production(self) -> None:
        """ Idle cycles and start/stop commands never increment the counter. """
        self.app._simulate_machine_step()
        self.assertEqual(self.registry.get_sample_value(PARTS_METRIC), 0)
        self.app.start_machine()
        self.assertEqual(self.registry.get_sample_value(PARTS_METRIC), 0)
        for expected in (1, 2, 3):
            self.app._simulate_machine_step()
            self.assertEqual(self.registry.get_sample_value(PARTS_METRIC), expected)
        self.app.stop_machine()
        for _ in range(3):
            self.app._simulate_machine_step()
            self.assertEqual(self.registry.get_sample_value(PARTS_METRIC), 3)
        self.app.start_machine()
        self.assertEqual(self.registry.get_sample_value(PARTS_METRIC), 3)
        self.app._simulate_machine_step()
        self.assertEqual(self.registry.get_sample_value(PARTS_METRIC), 4)

    def test_counter_reset_while_running(self) -> None:
        """ Reset the operator count while preserving cumulative production. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.app._simulate_machine_step()
        self.assert_metrics(parts=2, temperature=36.0, running=1)
        self.app.reset_counter()
        self.assertEqual(self.app.machine_snapshot().counter, 0)
        self.assert_metrics(parts=2, temperature=36.0, running=1)
        self.app._simulate_machine_step()
        self.assertEqual(self.app.machine_snapshot().counter, 1)
        self.assert_metrics(parts=3, temperature=44.0, running=1)

    def test_counter_reset_while_stopped(self) -> None:
        """ Resetting after a stop does not reset the cumulative counter. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.app.stop_machine()
        self.app.reset_counter()
        self.assertEqual(self.app.machine_snapshot().counter, 0)
        self.assert_metrics(parts=1, temperature=28.0, running=0)
        self.app._simulate_machine_step()
        self.assert_metrics(parts=1, temperature=23.0, running=0)

    def test_temperature_gauge_during_heating_and_cooling(self) -> None:
        """ The gauge tracks the measured temperature, including while stopped. """
        self.app.start_machine()
        for expected in (28.0, 36.0, 44.0, 52.0, 60.0):
            self.app._simulate_machine_step()
            self.assertEqual(self.app.machine_snapshot().temperature, expected)
            self.assertEqual(self.registry.get_sample_value(TEMPERATURE_METRIC), expected)
        self.app.stop_machine()
        for expected in (55.0, 50.0, 45.0, 40.0, 35.0, 30.0, 25.0, 20.0, 20.0):
            self.app._simulate_machine_step()
            self.assertEqual(self.app.machine_snapshot().temperature, expected)
            self.assertEqual(self.registry.get_sample_value(TEMPERATURE_METRIC), expected)
        self.assert_metrics(parts=5, temperature=20.0, running=0)

    def test_temperature_gauge_with_updated_settings(self) -> None:
        """ Setpoint changes affect subsequent measurements, not the gauge directly. """
        self.app.start_machine()
        self.app.set_operating_temperature(40.0)
        self.app.set_heating_rate(10.0)
        self.app.set_cooling_rate(3.0)
        self.assert_metrics(parts=0, temperature=20.0, running=1)
        self.app._simulate_machine_step()
        self.app._simulate_machine_step()
        self.assert_metrics(parts=2, temperature=40.0, running=1)
        with patch.object(demo_app.random, "uniform", return_value=35.0):
            self.app._simulate_machine_step()
        self.assert_metrics(parts=3, temperature=37.0, running=1)
        self.app.set_operating_temperature(60.0)
        self.assert_metrics(parts=3, temperature=37.0, running=1)
        self.app._simulate_machine_step()
        self.assert_metrics(parts=4, temperature=47.0, running=1)

    def test_metrics_ignore_stale_asset_attributes(self) -> None:
        """ Metrics reflect authoritative state, not delayed asset telemetry. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.app.status = "STOPPED"
        self.app.temperature = 100.0
        self.app.counter = 999
        self.assert_metrics(parts=1, temperature=28.0, running=1)
        self.app._simulate_machine_step()
        self.assert_metrics(parts=2, temperature=36.0, running=1)
        self.app.stop_machine()
        self.app.status = "RUNNING"
        self.app._simulate_machine_step()
        self.assert_metrics(parts=2, temperature=31.0, running=0)

    def test_independent_application_registries(self) -> None:
        """ Separate instances can register identical metric names independently. """
        other_registry = CollectorRegistry()
        other_app = create_test_app(self, metrics_registry=other_registry)
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.assert_metrics(parts=1, temperature=28.0, running=1)
        self.assertEqual(other_registry.get_sample_value(PARTS_METRIC), 0)
        self.assertEqual(other_registry.get_sample_value(TEMPERATURE_METRIC), 20.0)
        self.assertEqual(other_registry.get_sample_value(RUNNING_METRIC), 0)

        other_app.set_heating_rate(3.0)
        other_app.start_machine()
        other_app._simulate_machine_step()
        other_app._simulate_machine_step()
        other_app.stop_machine()
        self.assertEqual(other_registry.get_sample_value(PARTS_METRIC), 2)
        self.assertEqual(other_registry.get_sample_value(TEMPERATURE_METRIC), 26.0)
        self.assertEqual(other_registry.get_sample_value(RUNNING_METRIC), 0)
        self.assert_metrics(parts=1, temperature=28.0, running=1)
