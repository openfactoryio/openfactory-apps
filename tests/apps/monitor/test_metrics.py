""" Unit tests for the OpenFactory Monitor Prometheus metrics. """

from unittest import TestCase
from prometheus_client import CONTENT_TYPE_LATEST
from prometheus_client.parser import text_string_to_metric_families
from apps.monitor.src import metrics


class TestMonitorMetrics(TestCase):
    """ Tests for metric definitions and Prometheus text exposition. """

    # Expected metric names form part of the public monitoring interface.
    GAUGES = {
        "DEPLOYED_ASSETS": "openfactory_monitor_deployed_assets",
        "AVAILABLE_ASSETS": "openfactory_monitor_available_assets",
        "UNAVAILABLE_ASSETS": "openfactory_monitor_unavailable_assets",
        "APP_END_TO_END_LATENCY": "openfactory_monitor_asset_attribute_end_to_end_latency_seconds",
        "INGESTION_LATENCY": "openfactory_monitor_asset_attribute_ingestion_latency_seconds",
        "KSQLLATENCY": "openfactory_monitor_ksqldb_latency_seconds",
        "KAFKA_LATENCY": "openfactory_monitor_kafka_latency_seconds",
        "FAN_OUT_LAYER_LATENCY": "openfactory_monitor_fan_out_layer_latency_seconds",
        "OPCUA_LATENCY": "openfactory_monitor_opcua_end_to_end_latency_seconds",
        "OPCUA_GATEWAY_LATENCY": "openfactory_monitor_opcua_gateway_latency_seconds",
        "OPCUA_KAFKA_LATENCY": "openfactory_monitor_opcua_kafka_latency_seconds",
        "SHDR_LATENCY": "openfactory_monitor_shdr_end_to_end_latency_seconds",
        "SHDR_GATEWAY_LATENCY": "openfactory_monitor_shdr_gateway_latency_seconds",
        "SHDR_KAFKA_LATENCY": "openfactory_monitor_shdr_kafka_latency_seconds",
    }
    BUILD_INFO_NAME = "openfactory_monitor_build_info"

    def test_metric_definitions(self):
        """ Verify the names and types of all Monitor metric definitions. """
        for attr, name in self.GAUGES.items():
            with self.subTest(metric=name):
                family, = getattr(metrics, attr).collect()
                self.assertEqual(family.name, name)
                self.assertEqual(family.type, "gauge")
                sample, = family.samples
                self.assertEqual(sample.name, name)
                self.assertEqual(sample.labels, {})

        family, = metrics.BUILD_INFO.collect()
        self.assertEqual(family.name, "openfactory_monitor_build")
        self.assertEqual(family.type, "info")
        sample, = family.samples
        self.assertEqual(sample.name, self.BUILD_INFO_NAME)
        self.assertEqual(sample.value, 1.0)

    def test_metrics_endpoint_response(self):
        """ Verify the HTTP response and Prometheus content type. """
        response = metrics.metrics_endpoint()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], CONTENT_TYPE_LATEST)

    def test_metrics_endpoint_exposition(self):
        """
        Verify that all Monitor metrics and their values are exposed.

        Distinct gauge values detect incorrect metric mappings. The build
        information is represented as a gauge in Prometheus text exposition.
        Original collector values are restored after the test, including
        when an assertion fails, to avoid modifying shared registry state.
        """
        expected = {}
        for index, (attr, name) in enumerate(self.GAUGES.items()):
            gauge = getattr(metrics, attr)
            family, = gauge.collect()
            sample, = family.samples
            self.addCleanup(gauge.set, sample.value)

            # Asset counts are integers; latency samples are fractional seconds.
            value = index + 1 if index < 3 else (index + 1) / 8
            gauge.set(value)
            expected[name] = ({}, value)

        family, = metrics.BUILD_INFO.collect()
        sample, = family.samples
        self.addCleanup(metrics.BUILD_INFO.info, dict(sample.labels))
        metrics.BUILD_INFO.info({"version": "test-version"})
        expected[self.BUILD_INFO_NAME] = ({"version": "test-version"}, 1.0)

        response = metrics.metrics_endpoint()
        families = {
            family.name: family
            for family in text_string_to_metric_families(response.body.decode("utf-8"))
            if family.name.startswith("openfactory_monitor_")
        }

        # Ignore runtime metrics registered by other Prometheus collectors.
        self.assertEqual(set(families), set(expected))
        for name, (labels, value) in expected.items():
            with self.subTest(metric=name):
                family = families[name]
                self.assertEqual(family.type, "gauge")
                self.assertTrue(family.documentation)
                sample, = family.samples
                self.assertEqual(sample.name, name)
                self.assertEqual(sample.labels, labels)
                self.assertEqual(sample.value, value)
