""" Unit tests for the configurable machine parameters. """

from collections.abc import Callable
from unittest import TestCase

from ._support import create_test_app, demo_app


class TestMachineParameters(TestCase):
    """ Verify validation and publication of machine thermal settings. """

    def setUp(self) -> None:
        """ Initialize an isolated machine. """
        self.app = create_test_app(self)

    def assert_setting_updated(self, name: str, setter: Callable[[float], None], value: float) -> None:
        """
        Verify that changing a setting affects only the corresponding field.

        Args:
            name: Name of the machine state field and OpenFactory attribute.
            setter: Application method used to change the setting.
            value: Valid setting value to apply.
        """
        previous = self.app.machine_snapshot()
        setter(value)
        self.assertEqual(self.app.machine_snapshot(), previous._replace(**{name: value}))
        self.assertEqual(getattr(self.app, name).value, value)

    def assert_invalid_settings(self, name: str, setter: Callable[[float], None], minimum: float) -> None:
        """
        Verify that invalid values are rejected without changing machine state.

        Args:
            name: Name of the machine state field and OpenFactory attribute.
            setter: Application method used to change the setting.
            minimum: Lowest permitted setting value.
        """
        previous = self.app.machine_snapshot()
        attribute = getattr(self.app, name)
        original_value = attribute.value
        original_timestamp = attribute.timestamp
        for value in (minimum - 0.001, -1.0, float('inf'), float('-inf'), float('nan')):
            context = f"{name}={value!r}"
            with self.assertRaises(ValueError, msg=context):
                setter(value)
            self.assertIs(self.app.machine_snapshot(), previous, msg=context)
            self.assertEqual(getattr(self.app, name).value, original_value, msg=context)
            self.assertEqual(getattr(self.app, name).timestamp, original_timestamp, msg=context)
        self.app.logger.info.assert_not_called()

    def assert_setting_unchanged(self, name: str, setter: Callable[[float], None]) -> None:
        """
        Verify that reapplying the current value does not modify the machine.

        Args:
            name: Name of the machine state field and OpenFactory attribute.
            setter: Application method used to change the setting.
        """
        previous = self.app.machine_snapshot()
        attribute = getattr(self.app, name)
        timestamp = attribute.timestamp
        setter(getattr(previous, name))
        self.assertIs(self.app.machine_snapshot(), previous)
        self.assertEqual(getattr(self.app, name).value, getattr(previous, name))
        self.assertEqual(getattr(self.app, name).timestamp, timestamp)
        self.app.logger.info.assert_not_called()

    def test_set_operating_temperature(self) -> None:
        """ Publish a valid setpoint without changing current measurements. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.assert_setting_updated('operating_temperature', self.app.set_operating_temperature, 80.5)

    def test_set_heating_rate(self) -> None:
        """ Publish a valid heating rate without changing current measurements. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.assert_setting_updated('heating_rate', self.app.set_heating_rate, 3.25)

    def test_set_cooling_rate(self) -> None:
        """ Publish a valid cooling rate without changing current measurements. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.assert_setting_updated('cooling_rate', self.app.set_cooling_rate, 2.75)

    def test_minimum_operating_temperature(self) -> None:
        """ Ambient temperature is an accepted operating setpoint. """
        self.assert_setting_updated('operating_temperature', self.app.set_operating_temperature, demo_app.AMBIENT_TEMPERATURE)

    def test_minimum_heating_rate(self) -> None:
        """ The minimum permitted heating rate is accepted. """
        self.assert_setting_updated('heating_rate', self.app.set_heating_rate, demo_app.MIN_TEMPERATURE_RATE)

    def test_minimum_cooling_rate(self) -> None:
        """ The minimum permitted cooling rate is accepted. """
        self.assert_setting_updated('cooling_rate', self.app.set_cooling_rate, demo_app.MIN_TEMPERATURE_RATE)

    def test_invalid_operating_temperature(self) -> None:
        """ Reject non-finite and below-ambient setpoints. """
        self.assert_invalid_settings('operating_temperature', self.app.set_operating_temperature, demo_app.AMBIENT_TEMPERATURE)

    def test_invalid_heating_rate(self) -> None:
        """ Reject non-finite and below-minimum heating rates. """
        self.assert_invalid_settings('heating_rate', self.app.set_heating_rate, demo_app.MIN_TEMPERATURE_RATE)

    def test_invalid_cooling_rate(self) -> None:
        """ Reject non-finite and below-minimum cooling rates. """
        self.assert_invalid_settings('cooling_rate', self.app.set_cooling_rate, demo_app.MIN_TEMPERATURE_RATE)

    def test_unchanged_operating_temperature(self) -> None:
        """ Reapplying the current setpoint leaves its publication unchanged. """
        self.assert_setting_unchanged('operating_temperature', self.app.set_operating_temperature)

    def test_unchanged_heating_rate(self) -> None:
        """ Reapplying the current heating rate leaves its publication unchanged. """
        self.assert_setting_unchanged('heating_rate', self.app.set_heating_rate)

    def test_unchanged_cooling_rate(self) -> None:
        """ Reapplying the current cooling rate leaves its publication unchanged. """
        self.assert_setting_unchanged('cooling_rate', self.app.set_cooling_rate)
