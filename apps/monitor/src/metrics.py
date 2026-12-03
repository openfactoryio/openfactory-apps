from prometheus_client import Info, Gauge
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from fastapi import Response


# Prometheus metric naming convention
NAMESPACE = "openfactory"
SUBSYSTEM = "monitor"


# Metrics definitions
BUILD_INFO = Info(
    "build",
    "Build information for the OpenFactory Monitor",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

DEPLOYED_ASSETS = Gauge(
    "deployed_assets",
    "Number of assets currently deployed in OpenFactory",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

AVAILABLE_ASSETS = Gauge(
    "available_assets",
    "Number of assets currently available in OpenFactory",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

UNAVAILABLE_ASSETS = Gauge(
    "unavailable_assets",
    "Number of assets currently unavailable in OpenFactory",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

APP_END_TO_END_LATENCY = Gauge(
    "asset_attribute_end_to_end_latency_seconds",
    "End-to-end latency for Asset Attribute changes",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

INGESTION_LATENCY = Gauge(
    "asset_attribute_ingestion_latency_seconds",
    "Latency from Asset Attribute emission to ingestion",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

KSQLLATENCY = Gauge(
    "ksqldb_latency_seconds",
    "Latency introduced by KsqlDB transport",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

KAFKA_LATENCY = Gauge(
    "kafka_latency_seconds",
    "Latency introduced by Kafka transport (inside Kafka cluster)",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

FAN_OUT_LAYER_LATENCY = Gauge(
    "fan_out_layer_latency_seconds",
    "Latency introduced by the fan-out layer",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

OPCUA_LATENCY = Gauge(
    "opcua_end_to_end_latency_seconds",
    "End-to-end latency for OPCUA devices",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

OPCUA_GATEWAY_LATENCY = Gauge(
    "opcua_gateway_latency_seconds",
    "Latency introduced by the OPCUA Gateway",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

OPCUA_KAFKA_LATENCY = Gauge(
    "opcua_kafka_latency_seconds",
    "Latency introduced by the OPCUA Kafka transport (producer to asset-forwarder)",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

SHDR_LATENCY = Gauge(
    "shdr_end_to_end_latency_seconds",
    "End-to-end latency for SHDR devices",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

SHDR_GATEWAY_LATENCY = Gauge(
    "shdr_gateway_latency_seconds",
    "Latency introduced by the SHDR Gateway",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)

SHDR_KAFKA_LATENCY = Gauge(
    "shdr_kafka_latency_seconds",
    "Latency introduced by the SHDR Kafka transport (producer to asset-forwarder)",
    namespace=NAMESPACE,
    subsystem=SUBSYSTEM,
)


def metrics_endpoint():
    """
    FastAPI endpoint for Prometheus scraping.
    """
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
