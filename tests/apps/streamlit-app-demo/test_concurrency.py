""" Unit tests for machine state isolation and concurrent operations. """

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import TestCase
from unittest.mock import patch

from ._support import create_test_app, demo_app


class TestMachineState(TestCase):
    """ Verify snapshot isolation and resistance to stale attribute values. """

    def setUp(self) -> None:
        """ Initialize an isolated machine. """
        self.app = create_test_app(self)

    def test_snapshot_is_immutable(self) -> None:
        """ A caller cannot modify the authoritative snapshot in place. """
        snapshot = self.app.machine_snapshot()
        with self.assertRaises(AttributeError):
            setattr(snapshot, 'counter', 42)
        self.assertEqual(self.app.machine_snapshot().counter, 0)

    def test_previous_snapshot_is_preserved(self) -> None:
        """ Changes to the machine do not mutate previously returned snapshots. """
        previous = self.app.machine_snapshot()
        self.app.start_machine()
        self.app.set_operating_temperature(80.0)
        self.app.set_heating_rate(4.0)
        self.app.set_cooling_rate(2.0)
        self.app._simulate_machine_step()
        self.assertEqual(previous, demo_app.MachineState())
        self.assertEqual(self.app.machine_snapshot(), demo_app.MachineState(
            status='RUNNING', temperature=24.0, counter=1,
            operating_temperature=80.0, heating_rate=4.0, cooling_rate=2.0,
        ))

    def test_stale_attributes_do_not_control_simulation(self) -> None:
        """ The simulation uses local state rather than delayed asset telemetry. """
        self.app.set_operating_temperature(80.0)
        self.app.set_heating_rate(3.5)
        self.app.set_cooling_rate(2.5)
        self.app.start_machine()
        self.app._simulate_machine_step()
        previous = self.app.machine_snapshot()

        # In test mode, attribute assignments update the local OpenFactory
        # cache. Emulate delayed telemetry without invoking the NATS layer.
        self.app.status = 'STOPPED'
        self.app.temperature = 100.0
        self.app.counter = 999
        self.app.operating_temperature = 20.0
        self.app.heating_rate = 50.0
        self.app.cooling_rate = 50.0
        self.assertEqual(self.app.machine_snapshot(), previous)

        self.app._simulate_machine_step()
        self.assertEqual(self.app.machine_snapshot(), previous._replace(temperature=27.0, counter=2))
        self.assertEqual(self.app.temperature.value, 27.0)
        self.assertEqual(self.app.counter.value, 2)

        self.app.stop_machine()
        self.app.status = 'RUNNING'
        self.app._simulate_machine_step()
        self.assertEqual(self.app.machine_snapshot(), previous._replace(status='STOPPED', temperature=24.5, counter=2))

    def test_commands_rejected_before_initialization(self) -> None:
        """ Valid commands and simulation cycles cannot mutate an unready machine. """
        previous = self.app.machine_snapshot()
        commands = (
            ('start', self.app.start_machine),
            ('stop', self.app.stop_machine),
            ('reset', self.app.reset_counter),
            ('setpoint', lambda: self.app.set_operating_temperature(80.0)),
            ('heating', lambda: self.app.set_heating_rate(4.0)),
            ('cooling', lambda: self.app.set_cooling_rate(2.0)),
            ('simulation', self.app._simulate_machine_step),
        )
        with patch.object(self.app, '_machine_ready', False):
            for name, command in commands:
                with self.assertRaisesRegex(RuntimeError, 'initialization is not complete', msg=name):
                    command()
                self.assertIs(self.app.machine_snapshot(), previous, msg=name)
                for field in previous._fields:
                    self.assertEqual(getattr(self.app, field).value, getattr(previous, field),
                                     msg=f'{name}: {field}')
        self.app.logger.info.assert_not_called()


class TestMachineConcurrency(TestCase):
    """ Verify concurrent operations without relying on a particular thread order. """

    def setUp(self) -> None:
        """ Initialize an isolated machine. """
        self.app = create_test_app(self)

    def run_concurrently(self, *operations: Callable[[], None]) -> None:
        """
        Start operations together and propagate worker failures to the test.

        Args:
            *operations: No-argument functions to execute on separate threads.

        Note:
            The barrier coordinates the start; the timeout is only a safeguard
            against an incomplete barrier, not an assertion about execution speed.
        """
        barrier = Barrier(len(operations), timeout=10)

        def worker(operation: Callable[[], None]) -> None:
            """
            Wait for all workers before executing an operation.

            Args:
                operation: Function to execute after the barrier opens.
            """
            barrier.wait()
            operation()

        with ThreadPoolExecutor(max_workers=len(operations)) as executor:
            futures = [executor.submit(worker, operation) for operation in operations]
            for future in futures:
                future.result()

    def test_concurrent_simulation_cycles(self) -> None:
        """ Concurrent cycles produce all expected parts without lost increments. """
        self.app.start_machine()
        workers = 4
        cycles_per_worker = 50

        def simulate() -> None:
            """ Advance a fixed number of simulation cycles. """
            for _ in range(cycles_per_worker):
                self.app._simulate_machine_step()

        with patch.object(demo_app.random, 'uniform', return_value=60.0):
            self.run_concurrently(*([simulate] * workers))
        expected = workers * cycles_per_worker * demo_app.PARTS_PER_CYCLE
        state = self.app.machine_snapshot()
        self.assertEqual(state.counter, expected)
        self.assertEqual(self.app.counter.value, expected)
        self.assertEqual(state.temperature, 60.0)
        self.assertEqual(self.app.temperature.value, state.temperature)

    def test_concurrent_reset_and_simulation(self) -> None:
        """ A reset and one production cycle produce a valid serialized result. """
        self.app.start_machine()
        # A nonzero pre-existing count detects resurrection of the old counter.
        for _ in range(3):
            self.app._simulate_machine_step()
        self.run_concurrently(self.app.reset_counter, self.app._simulate_machine_step)
        state = self.app.machine_snapshot()
        # Reset may occur before or after the cycle. Both orders are valid.
        self.assertIn(state.counter, (0, demo_app.PARTS_PER_CYCLE))
        self.assertEqual(self.app.counter.value, state.counter)
        self.assertEqual(state.status, 'RUNNING')
        self.assertEqual(state.temperature, 52.0)
        self.app._simulate_machine_step()
        self.assertEqual(self.app.machine_snapshot().counter, state.counter + demo_app.PARTS_PER_CYCLE)

    def test_reset_waits_for_in_progress_cycle(self) -> None:
        """ Resetting during a paused cycle leaves no pre-reset production count. """
        self.app.start_machine()
        for _ in range(5):
            self.app._simulate_machine_step()

        cycle_entered = Event()
        release_cycle = Event()
        reset_started = Event()

        def fluctuation(lower: float, upper: float) -> float:
            """
            Pause a simulation cycle after it has read its machine state.

            Args:
                lower: Lower bound of the temperature fluctuation band.
                upper: Upper bound of the temperature fluctuation band.

            Returns:
                float: Deterministic midpoint of the fluctuation band.
            """
            cycle_entered.set()
            if not release_cycle.wait(timeout=10):
                raise TimeoutError('Simulation cycle was not released')
            return (lower + upper) / 2

        def reset() -> None:
            """ Announce the reset operation before invoking the command. """
            reset_started.set()
            self.app.reset_counter()

        with patch.object(demo_app.random, 'uniform', side_effect=fluctuation), \
                ThreadPoolExecutor(max_workers=2) as executor:
            cycle = executor.submit(self.app._simulate_machine_step)
            try:
                self.assertTrue(cycle_entered.wait(timeout=10), 'Simulation did not reach the fluctuation step')
                self.assertTrue(self.app._machine_lock.locked())
                reset_command = executor.submit(reset)
                self.assertTrue(reset_started.wait(timeout=10), 'Reset worker did not start')
            finally:
                release_cycle.set()
            cycle.result()
            reset_command.result()

        state = self.app.machine_snapshot()
        self.assertEqual(state.counter, 0)
        self.assertEqual(self.app.counter.value, 0)
        self.assertEqual(state.temperature, 60.0)
        self.assertEqual(state.status, 'RUNNING')

    def test_concurrent_settings_and_simulation(self) -> None:
        """ Independent setting changes and production do not overwrite each other. """
        self.app.start_machine()
        self.run_concurrently(
            lambda: self.app.set_operating_temperature(80.0),
            lambda: self.app.set_heating_rate(4.0),
            lambda: self.app.set_cooling_rate(2.0),
            self.app._simulate_machine_step,
        )
        state = self.app.machine_snapshot()
        self.assertEqual(state.operating_temperature, 80.0)
        self.assertEqual(state.heating_rate, 4.0)
        self.assertEqual(state.cooling_rate, 2.0)
        self.assertEqual(state.counter, demo_app.PARTS_PER_CYCLE)
        # The cycle uses either the original or the new heating rate.
        self.assertIn(state.temperature, (24.0, 28.0))
        for name in state._fields:
            self.assertEqual(getattr(self.app, name).value, getattr(state, name))
        self.app._simulate_machine_step()
        self.assertEqual(self.app.machine_snapshot().temperature, state.temperature + 4.0)

    def test_concurrent_start_and_stop(self) -> None:
        """ Concurrent control operations leave a consistent status and measurements. """
        self.run_concurrently(self.app.start_machine, self.app.stop_machine)
        state = self.app.machine_snapshot()
        self.assertIn(state.status, ('RUNNING', 'STOPPED'))
        self.assertEqual(self.app.status.value, state.status)
        self.assertEqual(state, demo_app.MachineState(status=state.status))
