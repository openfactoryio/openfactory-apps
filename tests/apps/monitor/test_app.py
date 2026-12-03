""" Unit tests for the OpenFactory Monitor application entry point. """

from unittest import TestCase
from unittest.mock import patch
from apps.monitor.src import app as monitor_app


class TestOpenFactoryMonitorApp(TestCase):
    """ Tests for the application startup configuration. """

    @patch.object(monitor_app, "OpenFactoryMonitorApp")
    @patch.object(monitor_app, "KSQLDBClient")
    def test_main_default_configuration(self, mock_ksql, mock_app):
        """ Test startup with default environment settings. """
        with patch.dict("os.environ", {}, clear=True):
            monitor_app.main()

        mock_ksql.assert_called_once_with(
            "http://localhost:8088", max_requests_per_connection=100
        )
        mock_app.assert_called_once_with(
            ksqlClient=mock_ksql.return_value,
            bootstrap_servers="localhost:9092",
            loglevel="INFO"
        )
        mock_app.return_value.run.assert_called_once_with()

    @patch.object(monitor_app, "OpenFactoryMonitorApp")
    @patch.object(monitor_app, "KSQLDBClient")
    def test_main_custom_configuration(self, mock_ksql, mock_app):
        """ Test startup with environment-specific settings. """
        env = {
            "KSQLDB_URL": "http://mock-ksql:8088",
            "KAFKA_BROKER": "mock-kafka:9092",
            "LOG_LEVEL": "DEBUG",
        }
        with patch.dict("os.environ", env, clear=True):
            monitor_app.main()

        mock_ksql.assert_called_once_with(
            "http://mock-ksql:8088", max_requests_per_connection=100
        )
        mock_app.assert_called_once_with(
            ksqlClient=mock_ksql.return_value,
            bootstrap_servers="mock-kafka:9092",
            loglevel="DEBUG"
        )
        mock_app.return_value.run.assert_called_once_with()
