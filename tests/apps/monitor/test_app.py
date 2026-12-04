""" Unit tests for the OpenFactory Monitor application. """

import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, call, patch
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


class TestMonitorInitialization(TestCase):
    """ Tests for Monitor initialization using the OpenFactory application test mode. """

    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"APP_UUID": "OPENFACTORY-MONITOR"}, clear=True))
        # The base application installs signal handlers even in test mode.
        self.enterContext(patch("openfactory.apps.ofaapp.signal.signal"))
        self.enterContext(patch("openfactory.apps.ofaapp.configure_logger"))
        self.ksql = Mock()
        self.openfactory = self.enterContext(patch.object(monitor_app, "OpenFactory"))
        self.build_info = self.enterContext(patch.object(monitor_app.metrics.BUILD_INFO, "info"))
        self.register_metrics = self.enterContext(patch.object(
            monitor_app.OpenFactoryMonitorApp, "register_prometheus_metrics", autospec=True
        ))
        self.monitor_opcua = self.enterContext(patch.object(
            monitor_app.OpenFactoryMonitorApp, "monitor_opcua_connector", autospec=True
        ))
        self.monitor_shdr = self.enterContext(patch.object(
            monitor_app.OpenFactoryMonitorApp, "monitor_shdr_connector", autospec=True
        ))

    def create_app(self):
        """ Instantiate the Monitor without connecting to external services. """
        return monitor_app.OpenFactoryMonitorApp(
            ksqlClient=self.ksql,
            bootstrap_servers="mock-kafka:9092",
            asset_router_url="http://mock-asset-router",
            test_mode=True,
        )

    def test_default_initialization(self):
        """ Test service configuration, buffers, probe subscription and metrics registration. """
        app = self.create_app()

        self.openfactory.assert_called_once_with(ksqlClient=self.ksql)
        self.assertIs(app.ofa, self.openfactory.return_value)
        self.assertEqual(app._attribute_callbacks["probe_event"], app.on_probe_event)
        self.assertEqual(app.latency_data, [])
        self.assertEqual(app.cmd_latency_data, [])
        self.assertEqual(app.opcua_latency_data, [])
        self.assertEqual(app.shdr_latency_data, [])
        self.assertIsNone(app.opcua_connector)
        self.assertIsNone(app.shdr_connector)
        self.monitor_opcua.assert_not_called()
        self.monitor_shdr.assert_not_called()
        self.build_info.assert_called_once_with({"version": "UNKNOWN"})
        self.register_metrics.assert_called_once_with(app, metrics_port=4000, metrics_path="/metrics")
        self.assertEqual(app.prometheus_metrics_path.value, "/metrics")

        routes = [route for route in app.api.routes if route.path == "/metrics"]
        self.assertEqual(len(routes), 1)
        self.assertIn("GET", routes[0].methods)
        self.assertIs(routes[0].endpoint, monitor_app.metrics.metrics_endpoint)

    def test_configured_build_version(self):
        """ Test build information with an explicitly configured application version. """
        with patch.dict("os.environ", {"APPLICATION_VERSION": "v1.2.3"}):
            self.create_app()

        self.build_info.assert_called_once_with({"version": "v1.2.3"})

    def test_opcua_probe_enabled(self):
        """ Test activation of the OPC UA probe only. """
        with patch.dict("os.environ", {"OPCUA_PROBE": "true", "SHDR_PROBE": "false"}):
            app = self.create_app()

        self.monitor_opcua.assert_called_once_with(app)
        self.monitor_shdr.assert_not_called()
        self.assertIsNone(app.shdr_connector)

    def test_shdr_probe_enabled(self):
        """ Test activation of the SHDR probe only. """
        with patch.dict("os.environ", {"OPCUA_PROBE": "false", "SHDR_PROBE": "true"}):
            app = self.create_app()

        self.monitor_shdr.assert_called_once_with(app)
        self.monitor_opcua.assert_not_called()
        self.assertIsNone(app.opcua_connector)

    def test_both_probes_enabled(self):
        """ Test simultaneous activation of both probes. """
        with patch.dict("os.environ", {"OPCUA_PROBE": "true", "SHDR_PROBE": "true"}):
            app = self.create_app()

        self.monitor_opcua.assert_called_once_with(app)
        self.monitor_shdr.assert_called_once_with(app)

    def test_probe_flags_require_true(self):
        """ Test that only the literal string 'true' enables a probe. """
        with patch.dict("os.environ", {"OPCUA_PROBE": "TRUE", "SHDR_PROBE": "1"}):
            app = self.create_app()

        self.monitor_opcua.assert_not_called()
        self.monitor_shdr.assert_not_called()
        self.assertIsNone(app.opcua_connector)
        self.assertIsNone(app.shdr_connector)


class TestMonitorOPCUAConnector(TestCase):
    """ Tests for the OPC UA monitoring probe lifecycle. """

    def setUp(self):
        self.app = SimpleNamespace(
            asset_uuid="OPENFACTORY-MONITOR",
            ksql=Mock(),
            bootstrap_servers="mock-kafka:9092",
            logger=Mock(),
            opcua_connector=Mock(),
            opcua_asset=Mock(),
            connect_opcua_probe=Mock(),
            on_opcua_probe_event=Mock(),
        )

    def test_monitor_opcua_connector(self):
        """ Test connector and server creation and probe asset subscription. """
        with (
            patch.object(monitor_app, "OPCUAConnector") as connector,
            patch.object(monitor_app, "OPCUAServer") as server,
            patch.object(monitor_app, "Asset") as asset,
        ):
            monitor_app.OpenFactoryMonitorApp.monitor_opcua_connector(self.app)

        connector.assert_called_once_with(
            deployment_strategy=None,
            ksqlClient=self.app.ksql,
            bootstrap_servers=self.app.bootstrap_servers,
        )
        self.assertIs(self.app.opcua_connector, connector.return_value)
        server.assert_called_once_with(self.app.logger)
        self.assertIs(self.app.opcua, server.return_value)
        self.app.connect_opcua_probe.assert_called_once_with()
        asset.assert_called_once_with(asset_uuid="OPCUA-PROBE", ksqlClient=self.app.ksql)
        self.assertIs(self.app.opcua_asset, asset.return_value)
        self.app.opcua_asset.subscribe_to_attribute.assert_called_once_with(
            attribute_id="probe", on_message=self.app.on_opcua_probe_event
        )

    def test_connect_opcua_probe(self):
        """ Test device configuration, deployment and registration. """
        with patch.object(monitor_app, "register_device_connector") as register:
            monitor_app.OpenFactoryMonitorApp.connect_opcua_probe(self.app)

        self.app.opcua_connector.deploy.assert_called_once()
        device = self.app.opcua_connector.deploy.call_args.kwargs["device"]
        self.assertIsInstance(device, monitor_app.Device)
        self.assertEqual(device.uuid, "OPCUA-PROBE")
        schema = device.connector
        self.assertIsInstance(schema, monitor_app.OPCUAConnectorSchema)
        self.assertEqual(schema.type, "opcua")
        self.assertEqual(schema.server.uri, "opc.tcp://openfactory-monitor:4840")
        self.assertEqual(schema.server.subscription.publishing_interval, 10)
        self.assertEqual(schema.server.subscription.sampling_interval, 0)
        self.assertEqual(set(schema.variables), {"probe"})
        self.assertEqual(schema.variables["probe"].browse_path, "0:Root/0:Objects/2:ProbeObject/2:Probe")
        self.assertEqual(schema.variables["probe"].tag, "Probe")
        self.app.opcua_connector.deploy.assert_called_once_with(device=device, yaml_config_file="")
        register.assert_called_once_with(device, self.app.ksql)
        self.assertIs(register.call_args.args[0], device)

    def test_deconnect_opcua_probe(self):
        """ Test subscription closure, connector teardown and device deregistration. """
        operations = Mock()
        operations.attach_mock(self.app.opcua_asset.close, "close")
        operations.attach_mock(self.app.opcua_connector.tear_down, "tear_down")
        with patch.object(monitor_app, "deregister_device_connector") as deregister:
            operations.attach_mock(deregister, "deregister")
            monitor_app.OpenFactoryMonitorApp.deconnect_opcua_probe(self.app)

        self.app.opcua_asset.close.assert_called_once_with()
        self.app.opcua_connector.tear_down.assert_called_once_with(device_uuid="OPCUA-PROBE")
        deregister.assert_called_once_with(
            device_uuid="OPCUA-PROBE", bootstrap_servers=self.app.bootstrap_servers
        )
        self.assertEqual(
            [operation[0] for operation in operations.mock_calls],
            ["close", "tear_down", "deregister"],
        )


class TestMonitorSHDRConnector(TestCase):
    """ Tests for the SHDR monitoring probe lifecycle. """

    def setUp(self):
        self.app = SimpleNamespace(
            asset_uuid="OPENFACTORY-MONITOR",
            ksql=Mock(),
            bootstrap_servers="mock-kafka:9092",
            logger=Mock(),
            shdr_connector=Mock(),
            shdr_asset=Mock(),
            connect_shdr_probe=Mock(),
            on_shdr_probe_event=Mock(),
        )

    def test_monitor_shdr_connector(self):
        """ Test connector and server creation and probe asset subscription. """
        with (
            patch.object(monitor_app, "SHDRConnector") as connector,
            patch.object(monitor_app, "SHDRServer") as server,
            patch.object(monitor_app, "Asset") as asset,
        ):
            monitor_app.OpenFactoryMonitorApp.monitor_shdr_connector(self.app)

        connector.assert_called_once_with(
            deployment_strategy=None,
            ksqlClient=self.app.ksql,
            bootstrap_servers=self.app.bootstrap_servers,
        )
        self.assertIs(self.app.shdr_connector, connector.return_value)
        server.assert_called_once_with(self.app.logger)
        self.assertIs(self.app.shdr, server.return_value)
        self.app.connect_shdr_probe.assert_called_once_with()
        asset.assert_called_once_with(asset_uuid="SHDR-PROBE", ksqlClient=self.app.ksql)
        self.assertIs(self.app.shdr_asset, asset.return_value)
        self.app.shdr_asset.subscribe_to_attribute.assert_called_once_with(
            attribute_id="probe", on_message=self.app.on_shdr_probe_event
        )

    def test_connect_shdr_probe(self):
        """ Test device configuration, deployment and registration. """
        with patch.object(monitor_app, "register_device_connector") as register:
            monitor_app.OpenFactoryMonitorApp.connect_shdr_probe(self.app)

        self.app.shdr_connector.deploy.assert_called_once()
        device = self.app.shdr_connector.deploy.call_args.kwargs["device"]
        self.assertIsInstance(device, monitor_app.Device)
        self.assertEqual(device.uuid, "SHDR-PROBE")
        schema = device.connector
        self.assertIsInstance(schema, monitor_app.SHDRConnectorSchema)
        self.assertEqual(schema.type, "shdr")
        self.assertEqual(schema.host, "openfactory-monitor")
        self.assertEqual(schema.port, 7878)
        self.assertEqual(set(schema.data), {"probe"})
        self.assertEqual(schema.data["probe"].tag, "Probe")
        self.assertEqual(schema.data["probe"].type, "Events")
        self.app.shdr_connector.deploy.assert_called_once_with(device=device, yaml_config_file="")
        register.assert_called_once_with(device, self.app.ksql)
        self.assertIs(register.call_args.args[0], device)

    def test_deconnect_shdr_probe(self):
        """ Test subscription closure, connector teardown and device deregistration. """
        operations = Mock()
        operations.attach_mock(self.app.shdr_asset.close, "close")
        operations.attach_mock(self.app.shdr_connector.tear_down, "tear_down")
        with patch.object(monitor_app, "deregister_device_connector") as deregister:
            operations.attach_mock(deregister, "deregister")
            monitor_app.OpenFactoryMonitorApp.deconnect_shdr_probe(self.app)

        self.app.shdr_asset.close.assert_called_once_with()
        self.app.shdr_connector.tear_down.assert_called_once_with(device_uuid="SHDR-PROBE")
        deregister.assert_called_once_with(
            device_uuid="SHDR-PROBE", bootstrap_servers=self.app.bootstrap_servers
        )
        self.assertEqual(
            [operation[0] for operation in operations.mock_calls],
            ["close", "tear_down", "deregister"],
        )


class TestMonitorShutdown(TestCase):
    """ Tests for conditional cleanup of monitoring probes at shutdown. """

    def setUp(self):
        self.app = SimpleNamespace(
            shdr_connector=None,
            opcua_connector=None,
            deconnect_shdr_probe=Mock(),
            deconnect_opcua_probe=Mock(),
        )

    def test_shutdown_without_connectors(self):
        """ Test that no cleanup is performed when both probes are disabled. """
        monitor_app.OpenFactoryMonitorApp.app_event_loop_stopped(self.app)

        self.app.deconnect_shdr_probe.assert_not_called()
        self.app.deconnect_opcua_probe.assert_not_called()

    def test_shutdown_with_opcua_connector(self):
        """ Test cleanup when only the OPC UA probe is enabled. """
        self.app.opcua_connector = Mock()

        monitor_app.OpenFactoryMonitorApp.app_event_loop_stopped(self.app)

        self.app.deconnect_opcua_probe.assert_called_once_with()
        self.app.deconnect_shdr_probe.assert_not_called()

    def test_shutdown_with_shdr_connector(self):
        """ Test cleanup when only the SHDR probe is enabled. """
        self.app.shdr_connector = Mock()

        monitor_app.OpenFactoryMonitorApp.app_event_loop_stopped(self.app)

        self.app.deconnect_shdr_probe.assert_called_once_with()
        self.app.deconnect_opcua_probe.assert_not_called()

    def test_shutdown_with_both_connectors(self):
        """ Test cleanup when both monitoring probes are enabled. """
        self.app.shdr_connector = Mock()
        self.app.opcua_connector = Mock()

        monitor_app.OpenFactoryMonitorApp.app_event_loop_stopped(self.app)

        self.app.deconnect_shdr_probe.assert_called_once_with()
        self.app.deconnect_opcua_probe.assert_called_once_with()


class TestMonitorAsyncExecution(IsolatedAsyncioTestCase):
    """ Tests for asynchronous metrics collection and the Monitor main loop. """

    def setUp(self):
        self.app = SimpleNamespace(
            logger=Mock(),
            asset_uuid="OPENFACTORY-MONITOR",
            METRICS_UPDATE_INTERVAL=monitor_app.OpenFactoryMonitorApp.METRICS_UPDATE_INTERVAL,
            _update_metrics_sync=Mock(),
            update_metrics=AsyncMock(),
            method=Mock(),
            probe_event=None,
            shdr_connector=None,
            opcua_connector=None,
            shdr=SimpleNamespace(start=AsyncMock()),
            opcua=SimpleNamespace(start=AsyncMock()),
        )

    async def test_update_metrics(self):
        """ Test delegation of synchronous metrics collection to a worker thread. """
        to_thread = AsyncMock()
        with patch.object(monitor_app, "asyncio", SimpleNamespace(to_thread=to_thread)):
            await monitor_app.OpenFactoryMonitorApp.update_metrics(self.app)

        to_thread.assert_awaited_once_with(self.app._update_metrics_sync)
        self.app._update_metrics_sync.assert_not_called()

    async def _run_main_loop(self, clock_values, timestamps):
        """ Run a finite number of iterations and await all started probe tasks. """
        monotonic = Mock(side_effect=clock_values)
        sleep = AsyncMock(side_effect=[None] * (len(clock_values) - 1) + [asyncio.CancelledError()])
        tasks = []

        def create_task(coro):
            task = asyncio.create_task(coro)
            tasks.append(task)
            return task

        async_api = SimpleNamespace(sleep=sleep, create_task=Mock(side_effect=create_task))
        try:
            # Patch the module bindings, not the process-wide event loop clock or sleep.
            with patch.object(monitor_app, "time", SimpleNamespace(monotonic=monotonic)), \
                    patch.object(monitor_app, "asyncio", async_api), \
                    patch.object(monitor_app, "current_timestamp", side_effect=timestamps) as timestamp:
                with self.assertRaises(asyncio.CancelledError):
                    await monitor_app.OpenFactoryMonitorApp.async_main_loop(self.app)

            self.assertEqual(monotonic.call_count, len(clock_values))
            self.assertEqual(timestamp.call_count, len(timestamps))
            self.assertEqual(sleep.await_args_list, [call(1)] * len(clock_values))
            # The mocked server start methods return immediately.
            await asyncio.gather(*tasks)
            return async_api.create_task.call_count
        finally:
            # Prevent leaked tasks even if an assertion or the main loop fails.
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def test_main_loop_periodic_updates_and_probes(self):
        """
        Test periodic metrics collection and probe emission.

        Monotonic clock (seconds):
            100       114  115       129  130
             |         |    |         |    |
           update      -  update      -  update

        Attribute and command probes are emitted at every iteration.
        """
        clock_values = [100, 114, 115, 129, 130]
        timestamps = [f"2026-01-01T00:00:0{i}Z" for i in range(5)]
        update_iterations = []
        emitted_events = []

        def update_metrics():
            update_iterations.append(self.app.method.call_count)

        def emit_command(*args, **kwargs):
            emitted_events.append(self.app.probe_event)

        self.app.update_metrics.side_effect = update_metrics
        self.app.method.side_effect = emit_command

        tasks_started = await self._run_main_loop(clock_values, timestamps)

        self.assertEqual(update_iterations, [0, 2, 4])
        self.assertEqual(self.app.update_metrics.await_count, 3)
        self.assertEqual(emitted_events, timestamps)
        self.assertEqual(self.app.probe_event, timestamps[-1])
        self.assertEqual(self.app.method.call_args_list, [
            call("probe_cmd", sender_uuid=self.app.asset_uuid, args=[("probe", ts)])
            for ts in timestamps
        ])
        self.assertEqual(tasks_started, 0)

    async def _assert_probe_startup(self, opcua_enabled, shdr_enabled):
        """ Verify that only enabled probe server tasks are started. """
        self.app.opcua_connector = Mock() if opcua_enabled else None
        self.app.shdr_connector = Mock() if shdr_enabled else None

        tasks_started = await self._run_main_loop([100, 101], [
            "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z",
        ])

        self.assertEqual(tasks_started, int(opcua_enabled) + int(shdr_enabled))
        if opcua_enabled:
            self.app.opcua.start.assert_called_once_with()
            self.app.opcua.start.assert_awaited_once_with()
        else:
            self.app.opcua.start.assert_not_called()
        if shdr_enabled:
            self.app.shdr.start.assert_called_once_with()
            self.app.shdr.start.assert_awaited_once_with()
        else:
            self.app.shdr.start.assert_not_called()

    async def test_main_loop_without_connectors(self):
        """ Test that disabled probe servers are not started. """
        await self._assert_probe_startup(False, False)

    async def test_main_loop_with_opcua_connector(self):
        """ Test startup with only the OPC UA probe enabled. """
        await self._assert_probe_startup(True, False)

    async def test_main_loop_with_shdr_connector(self):
        """ Test startup with only the SHDR probe enabled. """
        await self._assert_probe_startup(False, True)

    async def test_main_loop_with_both_connectors(self):
        """ Test startup with both monitoring probes enabled. """
        await self._assert_probe_startup(True, True)
