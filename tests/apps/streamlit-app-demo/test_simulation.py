""" Unit tests for machine simulation and asynchronous execution. """

import asyncio
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, call, patch

from ._support import create_test_app, demo_app


class TestMachineSimulation(TestCase):
    """ Deterministic tests for the machine's thermal and production model. """

    def setUp(self) -> None:
        """ Initialize an isolated machine. """
        self.app = create_test_app(self)

    def assert_measurements(self, temperature: float, counter: int) -> None:
        """
        Verify simulation results and their corresponding local asset attributes.

        Args:
            temperature: Expected machine temperature in degrees Celsius.
            counter: Expected resettable production count.
        """
        state = self.app.machine_snapshot()
        self.assertAlmostEqual(state.temperature, temperature, places=7)
        self.assertEqual(state.counter, counter)
        self.assertAlmostEqual(self.app.temperature.value, temperature, places=7)
        self.assertEqual(self.app.counter.value, counter)

    def test_stopped_at_ambient_temperature(self) -> None:
        """ An idle machine stays at ambient temperature without producing parts. """
        for _ in range(3):
            self.app._simulate_machine_step()
            self.assert_measurements(20.0, 0)

    def test_heating_and_production(self) -> None:
        """ Produce parts immediately while heating towards the default setpoint. """
        self.app.start_machine()
        with patch.object(demo_app.random, "uniform") as fluctuation:
            for cycle, temperature in enumerate((28.0, 36.0, 44.0, 52.0, 60.0), start=1):
                with self.subTest(cycle=cycle):
                    self.app._simulate_machine_step()
                    self.assert_measurements(temperature, cycle)
            fluctuation.assert_not_called()

    def test_fluctuation_within_operating_band(self) -> None:
        """ Random targets respect the setpoint band and thermal rate limits. """
        self.app.start_machine()
        for _ in range(5):
            self.app._simulate_machine_step()
        with patch.object(demo_app.random, "uniform", side_effect=[65.0, 55.0, 55.0]) as fluctuation:
            for cycle, temperature in enumerate((65.0, 60.0, 55.0), start=6):
                with self.subTest(cycle=cycle):
                    self.app._simulate_machine_step()
                    self.assert_measurements(temperature, cycle)
            self.assertEqual(fluctuation.call_args_list, [call(55.0, 65.0)] * 3)

    def test_operating_band_never_below_ambient(self) -> None:
        """ At a low setpoint, the random target range is clipped to ambient. """
        self.app.set_operating_temperature(20.0)
        self.app.start_machine()
        with patch.object(demo_app.random, "uniform", side_effect=[25.0, 20.0]) as fluctuation:
            self.app._simulate_machine_step()
            self.assert_measurements(25.0, 1)
            self.app._simulate_machine_step()
            self.assert_measurements(20.0, 2)
            self.assertEqual(fluctuation.call_args_list, [call(20.0, 25.0)] * 2)

    def test_cooling_after_stop(self) -> None:
        """ Stop production and cool gradually without dropping below ambient. """
        self.app.start_machine()
        for _ in range(3):
            self.app._simulate_machine_step()
        self.app.stop_machine()
        for temperature in (39.0, 34.0, 29.0, 24.0, 20.0, 20.0):
            with self.subTest(temperature=temperature):
                self.app._simulate_machine_step()
                self.assert_measurements(temperature, 3)

    def test_restart_during_cooling(self) -> None:
        """ Restart heating from the current temperature and resume production. """
        self.app.start_machine()
        for _ in range(3):
            self.app._simulate_machine_step()
        self.app.stop_machine()
        self.app._simulate_machine_step()
        self.assert_measurements(39.0, 3)
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.assert_measurements(47.0, 4)

    def test_increase_operating_temperature(self) -> None:
        """ A higher setpoint causes rate-limited heating during production. """
        self.app.start_machine()
        for _ in range(5):
            self.app._simulate_machine_step()
        self.app.set_operating_temperature(78.0)
        self.assert_measurements(60.0, 5)
        with patch.object(demo_app.random, "uniform", return_value=78.0):
            for cycle, temperature in enumerate((68.0, 76.0, 78.0), start=6):
                self.app._simulate_machine_step()
                self.assert_measurements(temperature, cycle)

    def test_decrease_operating_temperature(self) -> None:
        """ A lower setpoint causes rate-limited cooling during production. """
        self.app.start_machine()
        for _ in range(5):
            self.app._simulate_machine_step()
        self.app.set_operating_temperature(47.0)
        self.assert_measurements(60.0, 5)
        with patch.object(demo_app.random, "uniform", return_value=47.0):
            for cycle, temperature in enumerate((55.0, 50.0, 47.0), start=6):
                self.app._simulate_machine_step()
                self.assert_measurements(temperature, cycle)

    def test_change_heating_rate_while_running(self) -> None:
        """ The next simulation cycle uses the newly configured heating rate. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.app.set_heating_rate(3.5)
        self.assert_measurements(28.0, 1)
        self.app._simulate_machine_step()
        self.assert_measurements(31.5, 2)

    def test_change_cooling_rate_while_running(self) -> None:
        """ The configured cooling rate applies to reductions of the setpoint. """
        self.app.start_machine()
        for _ in range(5):
            self.app._simulate_machine_step()
        self.app.set_cooling_rate(2.5)
        self.app.set_operating_temperature(40.0)
        self.app._simulate_machine_step()
        self.assert_measurements(57.5, 6)

    def test_change_cooling_rate_while_stopped(self) -> None:
        """ A cooling rate change takes effect even when production is stopped. """
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.app.stop_machine()
        self.app.set_cooling_rate(2.5)
        self.assert_measurements(28.0, 1)
        self.app._simulate_machine_step()
        self.assert_measurements(25.5, 1)

    def test_temperature_rounding(self) -> None:
        """ Temperature is rounded to two decimal places before publication. """
        self.app.set_heating_rate(1.234)
        self.app.start_machine()
        self.app._simulate_machine_step()
        self.assert_measurements(21.23, 1)


class TestAsyncMachineSimulation(IsolatedAsyncioTestCase):
    """ Tests of the background loop without starting the embedded server. """

    def setUp(self) -> None:
        """ Initialize the machine and its isolated dependencies. """
        self.app = create_test_app(self)

    async def test_loop_executes_cycles_until_cancelled(self) -> None:
        """ Execute cycles at the configured interval and propagate cancellation. """
        self.app.start_machine()
        sleeper = AsyncMock(side_effect=[None, asyncio.CancelledError()])
        with patch.object(demo_app.asyncio, "sleep", sleeper):
            with self.assertRaises(asyncio.CancelledError):
                await self.app.async_main_loop()
        self.assertEqual(self.app.machine_snapshot().counter, 2)
        self.assertEqual(sleeper.await_args_list, [call(demo_app.SIMULATION_INTERVAL)] * 2)
        self.assertIn(call("Machine simulation started"), self.app.logger.info.call_args_list)
        self.assertEqual(self.app.logger.info.call_args_list[-1], call("Machine simulation stopped"))

    async def test_loop_propagates_simulation_error(self) -> None:
        """ Unexpected simulation errors are not silently ignored. """
        with patch.object(self.app, "_simulate_machine_step", side_effect=RuntimeError("simulation failed")), \
                patch.object(demo_app.asyncio, "sleep", new_callable=AsyncMock) as sleeper:
            with self.assertRaisesRegex(RuntimeError, "simulation failed"):
                await self.app.async_main_loop()
            sleeper.assert_not_awaited()
        self.assertEqual(self.app.logger.info.call_args_list, [
            call("Machine simulation started"), call("Machine simulation stopped"),
        ])
