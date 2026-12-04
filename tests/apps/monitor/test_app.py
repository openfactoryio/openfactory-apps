""" Unit tests for the OpenFactory Monitor application. """

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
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


class TestMonitorLatency(TestCase):
    """
    Tests for the Monitor probe latency calculations.

    Application attribute probe (seconds relative to 00:00:00 UTC):

        0.000  Attribute emission (VALUE)
           |
           |  ksqlDB: 0.125 s
           v
        0.125  Application timestamp (timestamp)
           |
           |  Ingestion: 0.250 s
           v
        0.375  Kafka timestamp (kafka_timestamp)
           |
           |  Kafka: 0.500 s
           v
        0.875  Asset forwarder (asset_forwarder_timestamp)
           |
           |  Fan-out: 1.000 s
           v
        1.875  Monitor reception (current_timestamp)

        End-to-end: 1.875 s

    OPC UA and SHDR probes use the same timestamps, with device emission
    at 0.000 s and ingestion_timestamp at 0.125 s. The gateway latency
    is 0.250 s, Kafka latency is 0.500 s and end-to-end latency is 1.875 s.

    The command probe is emitted at 1.250 s and received at 1.875 s,
    resulting in an end-to-end latency of 0.625 s.
    """

    def setUp(self):
        self.app = SimpleNamespace(
            logger=Mock(),
            latency_data=[],
            cmd_latency_data=[],
            opcua_latency_data=[],
            shdr_latency_data=[],
        )
        timestamp = patch.object(
            monitor_app, "current_timestamp",
            return_value="2026-01-01T00:00:01.875Z"
        )
        timestamp.start()
        self.addCleanup(timestamp.stop)

    def test_probe_cmd(self):
        """ Test command end-to-end latency in seconds. """
        monitor_app.OpenFactoryMonitorApp.probe_cmd(
            self.app, "2026-01-01T00:00:01.250Z"
        )

        self.assertEqual(self.app.cmd_latency_data, [
            {"cmd_end_to_end_latency": 0.625},
        ])

    def test_on_probe_event(self):
        """ Test application attribute latency and its individual components. """
        msg_value = {
            "VALUE": "2026-01-01T00:00:00.000Z",
            "attributes": {
                "timestamp": "2026-01-01T00:00:00.125Z",
                "kafka_timestamp": "2026-01-01T00:00:00.375Z",
                "asset_forwarder_timestamp": "2026-01-01T00:00:00.875Z",
            },
        }

        monitor_app.OpenFactoryMonitorApp.on_probe_event(self.app, None, msg_value)

        self.assertEqual(self.app.latency_data, [
            {
                "app_ts": "2026-01-01T00:00:00.125Z",
                "now": "2026-01-01T00:00:01.875Z",
                "end_to_end_latency": 1.875,
                "ksqldb_latency": 0.125,
                "ingestion_latency": 0.25,
                "kafka_latency": 0.5,
                "fan_out_layer_latency": 1.0,
            },
        ])

    def test_on_opcua_probe_event(self):
        """ Test OPC UA end-to-end, gateway and Kafka latency. """
        msg_value = {
            "VALUE": "2026-01-01T00:00:00.000Z",
            "attributes": {
                "ingestion_timestamp": "2026-01-01T00:00:00.125Z",
                "kafka_timestamp": "2026-01-01T00:00:00.375Z",
                "asset_forwarder_timestamp": "2026-01-01T00:00:00.875Z",
            },
        }

        monitor_app.OpenFactoryMonitorApp.on_opcua_probe_event(self.app, None, msg_value)

        self.assertEqual(self.app.opcua_latency_data, [
            {
                "opcua_end_to_end_latency": 1.875,
                "opcua_gateway_latency": 0.25,
                "opcua_kafka_latency": 0.5,
            },
        ])

    def test_on_shdr_probe_event(self):
        """ Test SHDR end-to-end, gateway and Kafka latency. """
        msg_value = {
            "VALUE": "2026-01-01T00:00:00.000Z",
            "attributes": {
                "ingestion_timestamp": "2026-01-01T00:00:00.125Z",
                "kafka_timestamp": "2026-01-01T00:00:00.375Z",
                "asset_forwarder_timestamp": "2026-01-01T00:00:00.875Z",
            },
        }

        monitor_app.OpenFactoryMonitorApp.on_shdr_probe_event(self.app, None, msg_value)

        self.assertEqual(self.app.shdr_latency_data, [
            {
                "shdr_end_to_end_latency": 1.875,
                "shdr_gateway_latency": 0.25,
                "shdr_kafka_latency": 0.5,
            },
        ])
