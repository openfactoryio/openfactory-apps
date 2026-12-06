""" Unit tests for the non-visual logic of the Streamlit demo dashboard. """

import sys
from datetime import datetime, timezone
from importlib import import_module
from typing import Any
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

from ._support import demo_app


class SessionState(dict[str, Any]):
    """ In-memory session state supporting both item and attribute access. """

    def __getattr__(self, name: str) -> Any:
        """
        Retrieve a session value using attribute access.

        Args:
            name: Session state key.

        Returns:
            Value associated with the key.

        Raises:
            AttributeError: If the key is absent.
        """
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error

    def __setattr__(self, name: str, value: Any) -> None:
        """
        Store a session value using attribute access.

        Args:
            name: Session state key.
            value: Value to store.
        """
        self[name] = value


class TestDashboardLogic(TestCase):
    """ Verify history, configuration drafts and setting submission without a UI. """

    @classmethod
    def setUpClass(cls) -> None:
        """ Import the dashboard using the same application module as the tests. """
        # The deployed dashboard imports `app` from its script directory.
        # Temporarily alias the qualified module without changing sys.path or
        # leaving a global `app` alias that could affect other applications.
        missing = object()
        previous = sys.modules.get("app", missing)
        sys.modules["app"] = demo_app
        try:
            cls.dashboard = import_module("apps.streamlit-app-demo.src.dashboard")
        finally:
            if previous is missing:
                sys.modules.pop("app", None)
            else:
                sys.modules["app"] = previous

    def setUp(self) -> None:
        """ Provide independent session state, clock and application doubles. """
        self.session = SessionState()
        self.st = MagicMock()
        self.st.session_state = self.session
        self.st.columns.side_effect = lambda count: [MagicMock() for _ in range(count)]
        self.app = Mock(spec=demo_app.DemoStreamlitApp)
        self.app.machine_snapshot.return_value = demo_app.MachineState(
            operating_temperature=80.0, heating_rate=12.0, cooling_rate=3.0,
        )
        self.clock = Mock(return_value=0.0)
        self.timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.enterContext(patch.object(self.dashboard, "st", self.st))
        self.enterContext(patch.object(self.dashboard, "monotonic", self.clock))
        date = self.enterContext(patch.object(self.dashboard, "datetime", wraps=datetime))
        date.now.return_value = self.timestamp

    def test_first_measurement(self) -> None:
        """ Store all measurements and the UTC timestamp in the session. """
        state = demo_app.MachineState(temperature=35.0, operating_temperature=70.0, counter=4)
        history = self.dashboard.record_measurements(state)
        self.assertEqual(history, [{
            "Time": self.timestamp,
            "Actual temperature": 35.0,
            "Operating temperature": 70.0,
            "Parts produced": 4,
        }])
        self.assertIs(history, self.session["machine_history"])
        self.assertEqual(self.session["last_sample_interval"], 0)

    def test_measurements_in_new_intervals_are_appended(self) -> None:
        """ Preserve earlier actual temperatures, setpoints and production counts. """
        self.dashboard.record_measurements(demo_app.MachineState(
            temperature=28.0, operating_temperature=60.0, counter=1,
        ))
        self.clock.return_value = self.dashboard.REFRESH_INTERVAL
        history = self.dashboard.record_measurements(demo_app.MachineState(
            temperature=36.0, operating_temperature=80.0, counter=2,
        ))
        self.assertEqual([row["Actual temperature"] for row in history], [28.0, 36.0])
        self.assertEqual([row["Operating temperature"] for row in history], [60.0, 80.0])
        self.assertEqual([row["Parts produced"] for row in history], [1, 2])

    def test_measurements_in_same_interval_are_replaced(self) -> None:
        """ Widget reruns replace the latest sample without adding extra samples. """
        self.dashboard.record_measurements(demo_app.MachineState(counter=1))
        self.clock.return_value = self.dashboard.REFRESH_INTERVAL
        self.dashboard.record_measurements(demo_app.MachineState(counter=2))
        self.clock.return_value = 1.5 * self.dashboard.REFRESH_INTERVAL
        history = self.dashboard.record_measurements(demo_app.MachineState(
            temperature=36.0, operating_temperature=90.0, counter=3,
        ))
        self.assertEqual(len(history), 2)
        self.assertEqual([row["Parts produced"] for row in history], [1, 3])
        self.assertEqual(history[-1]["Actual temperature"], 36.0)
        self.assertEqual(history[-1]["Operating temperature"], 90.0)

    def test_history_is_bounded(self) -> None:
        """ Retain only the most recent samples in chronological order. """
        count = self.dashboard.HISTORY_LENGTH + 5
        for index in range(count):
            self.clock.return_value = index * self.dashboard.REFRESH_INTERVAL
            self.dashboard.record_measurements(demo_app.MachineState(counter=index))
        history = self.session["machine_history"]
        self.assertEqual(len(history), self.dashboard.HISTORY_LENGTH)
        self.assertEqual([row["Parts produced"] for row in history], list(range(5, count)))

    def test_history_is_session_specific(self) -> None:
        """ Recording in another browser session does not alter the first history. """
        first = self.dashboard.record_measurements(demo_app.MachineState(counter=5))
        self.st.session_state = SessionState()
        second = self.dashboard.record_measurements(demo_app.MachineState(counter=10))
        self.assertIsNot(first, second)
        self.assertEqual([row["Parts produced"] for row in first], [5])
        self.assertEqual([row["Parts produced"] for row in second], [10])
        self.assertIs(self.session["machine_history"], first)

    def test_load_current_settings(self) -> None:
        """ Load applied values into drafts without calling any machine setter. """
        self.session.update(operating_temperature_input=42.0, heating_rate_input=2.0, cooling_rate_input=1.0)
        self.dashboard.load_current_settings(self.app)
        self.assertEqual(self.session, {
            "operating_temperature_input": 80.0,
            "heating_rate_input": 12.0,
            "cooling_rate_input": 3.0,
        })
        self.assertEqual(self.app.method_calls, [call.machine_snapshot()])

    def test_load_default_settings(self) -> None:
        """ Restore the default drafts without changing the applied machine settings. """
        self.dashboard.load_current_settings(self.app)
        self.app.reset_mock()
        self.dashboard.load_default_settings()
        self.assertEqual(self.session, {
            "operating_temperature_input": demo_app.DEFAULT_OPERATING_TEMPERATURE,
            "heating_rate_input": demo_app.DEFAULT_HEATING_RATE,
            "cooling_rate_input": demo_app.DEFAULT_COOLING_RATE,
        })
        self.assertEqual(self.app.method_calls, [])
        self.assertEqual(self.app.machine_snapshot().operating_temperature, 80.0)

    def test_initialize_settings_drafts(self) -> None:
        """ Initialize missing inputs from the current machine configuration. """
        # The live fragment and the forms are tested at their logic boundaries,
        # not through Streamlit's rendering or scheduling implementation.
        with patch.object(self.dashboard, "current_settings"), patch.object(self.dashboard, "setting_form"):
            self.dashboard.machine_settings(self.app)
        self.assertEqual(self.session, {
            "operating_temperature_input": 80.0,
            "heating_rate_input": 12.0,
            "cooling_rate_input": 3.0,
        })
        self.assertEqual(self.app.method_calls, [call.machine_snapshot()])

    def test_rerun_preserves_settings_drafts(self) -> None:
        """ Remote changes and full reruns preserve unsubmitted session inputs. """
        with patch.object(self.dashboard, "current_settings"), patch.object(self.dashboard, "setting_form"):
            self.dashboard.machine_settings(self.app)
            self.session.update(operating_temperature_input=95.0, heating_rate_input=7.0, cooling_rate_input=4.0)
            self.app.machine_snapshot.return_value = demo_app.MachineState(
                operating_temperature=110.0, heating_rate=15.0, cooling_rate=6.0,
            )
            self.dashboard.machine_settings(self.app)
        self.assertEqual(self.session, {
            "operating_temperature_input": 95.0,
            "heating_rate_input": 7.0,
            "cooling_rate_input": 4.0,
        })
        self.app.set_operating_temperature.assert_not_called()
        self.app.set_heating_rate.assert_not_called()
        self.app.set_cooling_rate.assert_not_called()

    def test_settings_use_corresponding_machine_methods(self) -> None:
        """ Connect each input to its own setter and minimum permitted value. """
        with patch.object(self.dashboard, "current_settings"), patch.object(self.dashboard, "setting_form") as form:
            self.dashboard.machine_settings(self.app)
        bindings = {entry.args[2]: (entry.args[3], entry.args[5]) for entry in form.call_args_list}
        self.assertEqual(bindings, {
            "operating_temperature_input": (demo_app.AMBIENT_TEMPERATURE, self.app.set_operating_temperature),
            "heating_rate_input": (demo_app.MIN_TEMPERATURE_RATE, self.app.set_heating_rate),
            "cooling_rate_input": (demo_app.MIN_TEMPERATURE_RATE, self.app.set_cooling_rate),
        })

    def test_form_not_submitted(self) -> None:
        """ Editing an input alone must not invoke the setter. """
        self.st.number_input.return_value = 90.0
        self.st.form_submit_button.return_value = False
        self.dashboard.setting_form("Operating temperature", "°C", "operating_temperature_input",
                                    demo_app.AMBIENT_TEMPERATURE, 1.0, self.app.set_operating_temperature)
        self.app.set_operating_temperature.assert_not_called()
        self.st.success.assert_not_called()
        self.st.error.assert_not_called()

    def test_form_submitted(self) -> None:
        """ Submit exactly one new value to the supplied machine setter. """
        self.st.number_input.return_value = 90.0
        self.st.form_submit_button.return_value = True
        self.dashboard.setting_form("Operating temperature", "°C", "operating_temperature_input",
                                    demo_app.AMBIENT_TEMPERATURE, 1.0, self.app.set_operating_temperature)
        self.app.set_operating_temperature.assert_called_once_with(90.0)
        self.app.set_heating_rate.assert_not_called()
        self.app.set_cooling_rate.assert_not_called()
        self.st.success.assert_called_once()
        self.st.error.assert_not_called()

    def test_form_reports_validation_error(self) -> None:
        """ Report a rejected setting without displaying a success notification. """
        self.st.number_input.return_value = 0.0
        self.st.form_submit_button.return_value = True
        self.app.set_heating_rate.side_effect = ValueError("Invalid heating rate")
        self.dashboard.setting_form("Heating rate", "°C/s", "heating_rate_input",
                                    demo_app.MIN_TEMPERATURE_RATE, 0.5, self.app.set_heating_rate)
        self.app.set_heating_rate.assert_called_once_with(0.0)
        self.st.error.assert_called_once_with("Invalid heating rate")
        self.st.success.assert_not_called()

    def test_form_propagates_unexpected_error(self) -> None:
        """ Do not disguise an unexpected application error as successful validation. """
        self.st.number_input.return_value = 90.0
        self.st.form_submit_button.return_value = True
        self.app.set_operating_temperature.side_effect = RuntimeError("Machine not ready")
        with self.assertRaisesRegex(RuntimeError, "Machine not ready"):
            self.dashboard.setting_form("Operating temperature", "°C", "operating_temperature_input",
                                        demo_app.AMBIENT_TEMPERATURE, 1.0, self.app.set_operating_temperature)
        self.st.success.assert_not_called()
        self.st.error.assert_not_called()
