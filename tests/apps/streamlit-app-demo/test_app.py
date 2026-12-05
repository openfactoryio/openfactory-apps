""" Unit tests for machine initialization, operator controls and startup. """

import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, call, patch

from ._support import create_test_app, demo_app


class TestDemoStreamlitApp(TestCase):
    """ Tests for the machine's initial state and control methods. """

    def setUp(self) -> None:
        """ Initialize an isolated machine for each test. """
        self.app = create_test_app(self)

    def test_initial_machine_state(self) -> None:
        """ The machine initially has the documented operational defaults. """
        self.assertEqual(self.app.machine_snapshot(), demo_app.MachineState(
            status="STOPPED",
            temperature=20.0,
            counter=0,
            operating_temperature=60.0,
            heating_rate=8.0,
            cooling_rate=5.0,
        ))

    def test_initial_machine_attributes(self) -> None:
        """ The public asset interface initially matches the machine state. """
        expected = {
            "status": ("STOPPED", "Events", "Machine.Status"),
            "temperature": (20.0, "Samples", "Machine.Temperature"),
            "counter": (0, "Samples", "Machine.Counter"),
            "operating_temperature": (60.0, "Samples", "Machine.OperatingTemperature"),
            "heating_rate": (8.0, "Samples", "Machine.HeatingRate"),
            "cooling_rate": (5.0, "Samples", "Machine.CoolingRate"),
        }
        for name, (value, kind, tag) in expected.items():
            attribute = getattr(self.app, name)
            self.assertEqual(attribute.value, value, msg=f"{name}: value")
            self.assertEqual(attribute.type, kind, msg=f"{name}: type")
            self.assertEqual(attribute.tag, tag, msg=f"{name}: tag")

    def test_start_machine(self) -> None:
        """ Starting changes the operating state but does not itself produce a part. """
        self.app.start_machine()
        self.assertEqual(self.app.machine_snapshot().status, "RUNNING")
        self.assertEqual(self.app.status.value, "RUNNING")
        self.assertEqual(self.app.machine_snapshot().counter, 0)
        self.assertEqual(self.app.machine_snapshot().temperature, 20.0)

    def test_start_running_machine(self) -> None:
        """ Repeated start commands leave production and temperature unchanged. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        previous = self.app.machine_snapshot()
        self.app.start_machine()
        self.assertEqual(self.app.machine_snapshot(), previous)
        self.assertEqual(self.app.status.value, "RUNNING")
        self.app.logger.info.assert_called_once_with("Machine started")

    def test_stop_machine(self) -> None:
        """ Stopping preserves the current temperature and production count. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        previous = self.app.machine_snapshot()
        self.app.stop_machine()
        self.assertEqual(self.app.machine_snapshot(), previous._replace(status="STOPPED"))
        self.assertEqual(self.app.status.value, "STOPPED")

    def test_stop_stopped_machine(self) -> None:
        """ Repeated stop commands have no effect on machine state. """
        self.app.start_machine()
        self.app.stop_machine()
        previous = self.app.machine_snapshot()
        self.app.stop_machine()
        self.assertEqual(self.app.machine_snapshot(), previous)
        self.assertEqual(self.app.status.value, "STOPPED")
        self.assertEqual(self.app.logger.info.call_args_list, [call("Machine started"), call("Machine stopped")])

    def test_reset_counter_while_running(self) -> None:
        """ Resetting production preserves temperature, settings and operating state. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        previous = self.app.machine_snapshot()
        self.app.reset_counter()
        self.assertEqual(self.app.machine_snapshot(), previous._replace(counter=0))
        self.assertEqual(self.app.counter.value, 0)
        self.app._simulate_machine_step()
        self.assertEqual(self.app.counter.value, 1)

    def test_reset_counter_while_stopped(self) -> None:
        """ The counter can also be reset while production is stopped. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.app.stop_machine()
        previous = self.app.machine_snapshot()
        self.app.reset_counter()
        self.assertEqual(self.app.machine_snapshot(), previous._replace(counter=0))
        self.assertEqual(self.app.counter.value, 0)


class TestApplicationStartup(TestCase):
    """ Tests for the demo's application factory and shared instance. """

    @patch.object(demo_app, "DemoStreamlitApp")
    @patch.object(demo_app, "KSQLDBClient")
    def test_create_app_default_configuration(self, mock_ksql: Mock, mock_app: Mock) -> None:
        """
        Create the app using default configuration values.

        Args:
            mock_ksql: Mocked ksqlDB client constructor.
            mock_app: Mocked demo application constructor.
        """
        with patch.dict(os.environ):
            for key in ("KSQLDB_URL", "KAFKA_BROKER", "LOG_LEVEL"):
                os.environ.pop(key, None)
            result = demo_app.create_app()
        mock_ksql.assert_called_once_with("http://localhost:8088")
        mock_app.assert_called_once_with(
            ksqlClient=mock_ksql.return_value,
            bootstrap_servers="localhost:9092",
            script_path=Path(demo_app.__file__).with_name("dashboard.py"),
            loglevel="INFO",
        )
        self.assertIs(result, mock_app.return_value)

    @patch.object(demo_app, "DemoStreamlitApp")
    @patch.object(demo_app, "KSQLDBClient")
    def test_create_app_custom_configuration(self, mock_ksql: Mock, mock_app: Mock) -> None:
        """
        Forward deployment environment values to the application constructor.

        Args:
            mock_ksql: Mocked ksqlDB client constructor.
            mock_app: Mocked demo application constructor.
        """
        env = {
            "KSQLDB_URL": "http://mock-ksql:8088",
            "KAFKA_BROKER": "mock-kafka:9092",
            "LOG_LEVEL": "DEBUG",
        }
        with patch.dict(os.environ, env):
            result = demo_app.create_app()
        mock_ksql.assert_called_once_with(env["KSQLDB_URL"])
        mock_app.assert_called_once_with(
            ksqlClient=mock_ksql.return_value,
            bootstrap_servers=env["KAFKA_BROKER"],
            script_path=Path(demo_app.__file__).with_name("dashboard.py"),
            loglevel=env["LOG_LEVEL"],
        )
        self.assertIs(result, mock_app.return_value)

    def test_get_app_before_initialization(self) -> None:
        """ Accessing the shared instance does not implicitly create an app. """
        with patch.object(demo_app, "_app", None), \
                patch.object(demo_app, "create_app") as factory:
            with self.assertRaisesRegex(RuntimeError, "not been initialized"):
                demo_app.get_app()
            factory.assert_not_called()

    def test_main_startup_sequence(self) -> None:
        """ Publish the shared instance and expose metrics before starting the app. """
        instance = Mock()

        def check_shared_instance() -> None:
            """ Check the instance is already accessible when exposing metrics. """
            self.assertIs(demo_app.get_app(), instance)

        instance.expose_metrics.side_effect = check_shared_instance
        with patch.object(demo_app, "_app", None), \
                patch.object(demo_app, "create_app", return_value=instance) as factory:
            demo_app.main()
            factory.assert_called_once_with()
            self.assertEqual(instance.method_calls, [call.expose_metrics(), call.run()])
            self.assertIs(demo_app.get_app(), instance)
            self.assertIs(demo_app.get_app(), instance)
            factory.assert_called_once_with()
