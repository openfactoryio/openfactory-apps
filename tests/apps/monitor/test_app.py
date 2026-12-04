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


class TestMonitorMetricsAggregation(TestCase):
    """
    Tests for synchronous metrics aggregation.

    Each populated latency buffer contains two samples with different values.
    The expected arithmetic means are checked against the OpenFactory
    attributes and the corresponding Prometheus gauge updates.
    """

    def setUp(self):
        self.app = SimpleNamespace(
            logger=Mock(),
            ofa=Mock(),
            latency_data=[],
            cmd_latency_data=[],
            opcua_latency_data=[],
            shdr_latency_data=[],
        )
        self.app.ofa.assets_uuid.return_value = []
        self.app.ofa.available_assets_uuid.return_value = []
        self.app.ofa.unavailable_assets_uuid.return_value = []

        self.metrics = Mock(spec=monitor_app.metrics)
        metrics_patch = patch.object(monitor_app, "metrics", self.metrics)
        metrics_patch.start()
        self.addCleanup(metrics_patch.stop)

        timestamp = patch.object(
            monitor_app, "current_timestamp",
            return_value="2026-01-01T00:00:15.000Z"
        )
        timestamp.start()
        self.addCleanup(timestamp.stop)

    def test_asset_counts(self):
        """ Test asset counts, Prometheus gauges and the update timestamp. """
        self.app.ofa.assets_uuid.return_value = ["ASSET-1", "ASSET-2", "ASSET-3"]
        self.app.ofa.available_assets_uuid.return_value = ["ASSET-1", "ASSET-2"]
        self.app.ofa.unavailable_assets_uuid.return_value = ["ASSET-3"]

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        self.assertEqual(self.app.deployed_assets, 3)
        self.assertEqual(self.app.available_assets, 2)
        self.assertEqual(self.app.unavailable_assets, 1)
        self.assertEqual(self.app.metrics_last_update, "2026-01-01T00:00:15.000Z")
        self.metrics.DEPLOYED_ASSETS.set.assert_called_once_with(3)
        self.metrics.AVAILABLE_ASSETS.set.assert_called_once_with(2)
        self.metrics.UNAVAILABLE_ASSETS.set.assert_called_once_with(1)
        self.app.ofa.assets_uuid.assert_called_once_with()
        self.app.ofa.available_assets_uuid.assert_called_once_with()
        self.app.ofa.unavailable_assets_uuid.assert_called_once_with()

    def test_zero_asset_counts(self):
        """ Test that asset counts are updated to zero when no assets exist. """
        self.app.deployed_assets = 3
        self.app.available_assets = 2
        self.app.unavailable_assets = 1

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        self.assertEqual(self.app.deployed_assets, 0)
        self.assertEqual(self.app.available_assets, 0)
        self.assertEqual(self.app.unavailable_assets, 0)
        self.metrics.DEPLOYED_ASSETS.set.assert_called_once_with(0)
        self.metrics.AVAILABLE_ASSETS.set.assert_called_once_with(0)
        self.metrics.UNAVAILABLE_ASSETS.set.assert_called_once_with(0)

    def test_application_latency_aggregation(self):
        """ Test means of all application attribute latency components. """
        self.app.latency_data.extend([
            {
                "end_to_end_latency": 1.875,
                "ksqldb_latency": 0.125,
                "ingestion_latency": 0.25,
                "kafka_latency": 0.5,
                "fan_out_layer_latency": 1.0,
            },
            {
                "end_to_end_latency": 5.625,
                "ksqldb_latency": 0.375,
                "ingestion_latency": 0.75,
                "kafka_latency": 1.5,
                "fan_out_layer_latency": 3.0,
            },
        ])

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        self.assertEqual(self.app.app_attribute_end_to_end_latency, 3.75)
        self.assertEqual(self.app.ksqldb_latency, 0.25)
        self.assertEqual(self.app.ingestion_latency, 0.5)
        self.assertEqual(self.app.kafka_latency, 1.0)
        self.assertEqual(self.app.fan_out_layer_latency, 2.0)
        self.metrics.APP_END_TO_END_LATENCY.set.assert_called_once_with(3.75)
        self.metrics.KSQLLATENCY.set.assert_called_once_with(0.25)
        self.metrics.INGESTION_LATENCY.set.assert_called_once_with(0.5)
        self.metrics.KAFKA_LATENCY.set.assert_called_once_with(1.0)
        self.metrics.FAN_OUT_LAYER_LATENCY.set.assert_called_once_with(2.0)
        self.assertEqual(self.app.latency_data, [])

    def test_command_latency_aggregation(self):
        """ Test command latency mean and clearing of command samples. """
        self.app.cmd_latency_data.extend([
            {"cmd_end_to_end_latency": 0.625},
            {"cmd_end_to_end_latency": 1.375},
        ])

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        self.assertEqual(self.app.app_cmd_end_to_end_latency, 1.0)
        self.assertEqual(self.app.cmd_latency_data, [])

    def test_opcua_latency_aggregation(self):
        """ Test OPC UA latency means and corresponding gauge updates. """
        self.app.opcua_latency_data.extend([
            {
                "opcua_end_to_end_latency": 3.0,
                "opcua_gateway_latency": 0.5,
                "opcua_kafka_latency": 1.0,
            },
            {
                "opcua_end_to_end_latency": 5.0,
                "opcua_gateway_latency": 1.0,
                "opcua_kafka_latency": 1.5,
            },
        ])

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        self.assertEqual(self.app.opcua_end_to_end_latency, 4.0)
        self.assertEqual(self.app.opcua_gateway_latency, 0.75)
        self.assertEqual(self.app.opcua_kafka_latency, 1.25)
        self.metrics.OPCUA_LATENCY.set.assert_called_once_with(4.0)
        self.metrics.OPCUA_GATEWAY_LATENCY.set.assert_called_once_with(0.75)
        self.metrics.OPCUA_KAFKA_LATENCY.set.assert_called_once_with(1.25)
        self.assertEqual(self.app.opcua_latency_data, [])

    def test_shdr_latency_aggregation(self):
        """ Test SHDR latency means and corresponding gauge updates. """
        self.app.shdr_latency_data.extend([
            {
                "shdr_end_to_end_latency": 4.0,
                "shdr_gateway_latency": 1.0,
                "shdr_kafka_latency": 2.0,
            },
            {
                "shdr_end_to_end_latency": 8.0,
                "shdr_gateway_latency": 2.0,
                "shdr_kafka_latency": 3.0,
            },
        ])

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        self.assertEqual(self.app.shdr_end_to_end_latency, 6.0)
        self.assertEqual(self.app.shdr_gateway_latency, 1.5)
        self.assertEqual(self.app.shdr_kafka_latency, 2.5)
        self.metrics.SHDR_LATENCY.set.assert_called_once_with(6.0)
        self.metrics.SHDR_GATEWAY_LATENCY.set.assert_called_once_with(1.5)
        self.metrics.SHDR_KAFKA_LATENCY.set.assert_called_once_with(2.5)
        self.assertEqual(self.app.shdr_latency_data, [])

    def test_empty_latency_buffers(self):
        """ Test that missing samples leave existing latency metrics unchanged. """
        latency_attributes = {
            "app_attribute_end_to_end_latency": 3.75,
            "ksqldb_latency": 0.25,
            "ingestion_latency": 0.5,
            "kafka_latency": 1.0,
            "fan_out_layer_latency": 2.0,
            "app_cmd_end_to_end_latency": 1.0,
            "opcua_end_to_end_latency": 4.0,
            "opcua_gateway_latency": 0.75,
            "opcua_kafka_latency": 1.25,
            "shdr_end_to_end_latency": 6.0,
            "shdr_gateway_latency": 1.5,
            "shdr_kafka_latency": 2.5,
        }
        for attribute, value in latency_attributes.items():
            setattr(self.app, attribute, value)

        monitor_app.OpenFactoryMonitorApp._update_metrics_sync(self.app)

        for attribute, value in latency_attributes.items():
            with self.subTest(attribute=attribute):
                self.assertEqual(getattr(self.app, attribute), value)

        for gauge in (
            "APP_END_TO_END_LATENCY", "KSQLLATENCY", "INGESTION_LATENCY",
            "KAFKA_LATENCY", "FAN_OUT_LAYER_LATENCY", "OPCUA_LATENCY",
            "OPCUA_GATEWAY_LATENCY", "OPCUA_KAFKA_LATENCY", "SHDR_LATENCY",
            "SHDR_GATEWAY_LATENCY", "SHDR_KAFKA_LATENCY",
        ):
            with self.subTest(gauge=gauge):
                getattr(self.metrics, gauge).set.assert_not_called()

        self.assertEqual(self.app.metrics_last_update, "2026-01-01T00:00:15.000Z")
        self.assertEqual(self.app.latency_data, [])
        self.assertEqual(self.app.cmd_latency_data, [])
        self.assertEqual(self.app.opcua_latency_data, [])
        self.assertEqual(self.app.shdr_latency_data, [])
