# OpenFactory Monitor

The OpenFactory Monitor is an OpenFactory application for monitoring the health and performance of an OpenFactory deployment. It provides asset availability statistics and latency measurements for the platform, applications, and SHDR and OPC UA connectors.

The monitor publishes its results as OpenFactory asset attributes and exposes Prometheus metrics for use in monitoring dashboards and alerting systems.

## Deployment

The monitor is distributed as a ready-to-use Docker image through the GitHub Container Registry (`ghcr.io/openfactoryio/monitor-app`). Cloning the repository or building the image is not required.

A running OpenFactory deployment and an OpenFactory CLI (`ofa`) configured to access it are required.

### 1. Application configuration

The following configuration should be saved as `app_monitor.yml`:

```yaml
apps:

  monitor-app:
    uuid: OPENFACTORY-MONITOR
    image: ghcr.io/openfactoryio/monitor-app:<version>
    image_pull_policy: always
    environment:
      - LOG_LEVEL=${OPENFACTORY_MONITOR_LOG_LEVEL:-INFO}
      - SHDR_PROBE=true
      - OPCUA_PROBE=true
    networks:
      - factory-net
```

> **Important:** `<version>` must be replaced with the release tag matching the deployed OpenFactory version (e.g. `v0.6.7`) before the application is deployed.

The asset UUID `OPENFACTORY-MONITOR` is used throughout this README as an example. Any valid, unique asset UUID suitable for the OpenFactory deployment may be assigned through the `uuid` field in the application configuration.

The Docker network specified under `networks` must be a network to which Prometheus is also connected for metrics collection. The example value `factory-net` must be adjusted if a different network is used for scraping application metrics in the deployment.

Further details on application configuration and deployment are provided in the OpenFactory deployment and usage guides.

### 2. Application deployment

The application is deployed using the OpenFactory deployment tool:

```sh
ofa device up app_monitor.yml
```

The published image is pulled by OpenFactory, and the monitor is deployed with the configured asset UUID (`OPENFACTORY-MONITOR` in this example).

Monitoring starts automatically. The application generates probe observations every second and updates its monitoring metrics every 15 seconds.

## Configuration

The example configuration enables both connector probes and uses `INFO` logging by default.

| Setting | Description |
| --- | --- |
| `OPENFACTORY_MONITOR_LOG_LEVEL` | Optional environment variable used by the deployment configuration to set the application log level (default: `INFO`). |
| `SHDR_PROBE` | SHDR connector monitoring is enabled when set to `true`. |
| `OPCUA_PROBE` | OPC UA connector monitoring is enabled when set to `true`. |

For more detailed logging, the following deployment command may be used:

```sh
OPENFACTORY_MONITOR_LOG_LEVEL=DEBUG ofa device up app_monitor.yml
```

### Connector probes

The monitor simulates devices and automatically deploys the corresponding connectors to measure their end-to-end latency, gateway latency, and Kafka latency. No physical SHDR or OPC UA devices are required.

| Probe | OpenFactory asset UUID |
| --- | --- |
| SHDR | `SHDR-PROBE` |
| OPC UA | `OPCUA-PROBE` |

A probe may be disabled by setting its environment variable to `false` in `app_monitor.yml` or by omitting the variable. The following configuration enables monitoring of the platform and OPC UA connector only:

```yaml
environment:
  - LOG_LEVEL=${OPENFACTORY_MONITOR_LOG_LEVEL:-INFO}
  - SHDR_PROBE=false
  - OPCUA_PROBE=true
```

The corresponding connector infrastructure must be available for each enabled probe. The monitor manages the probe connectors and deregisters their devices on normal application shutdown.

## Accessing monitoring data

### OpenFactory asset

Monitoring data is available through the asset UUID configured at deployment (`OPENFACTORY-MONITOR` in this example), using the usual OpenFactory asset access mechanisms.

The main attributes include:

| Attribute | Description |
| --- | --- |
| `deployed_assets` | Number of deployed assets. |
| `available_assets` | Number of available assets. |
| `unavailable_assets` | Number of unavailable assets. |
| `metrics_last_update` | Timestamp of the last asset-count update. |
| `app_cmd_end_to_end_latency` | End-to-end application command latency. |
| `app_attribute_end_to_end_latency` | End-to-end application attribute latency. |
| `ingestion_latency` | Application attribute ingestion latency. |
| `ksqldb_latency` | ksqlDB latency. |
| `kafka_latency` | Kafka transport latency. |
| `fan_out_layer_latency` | Asset fan-out layer latency. |
| `shdr_end_to_end_latency`, `shdr_gateway_latency`, `shdr_kafka_latency` | SHDR connector latency measurements. |
| `opcua_end_to_end_latency`, `opcua_gateway_latency`, `opcua_kafka_latency` | OPC UA connector latency measurements. |

### Prometheus

The monitor is automatically discovered and scraped by Prometheus when OpenFactory application metrics collection is enabled in the Prometheus deployment. No monitor-specific scrape configuration is required.

### Optional direct access to the metrics endpoint

Direct access to the metrics endpoint is not required for Prometheus metrics collection. If direct access is desired, the endpoint may be exposed through Traefik using the optional `routing` section.

The complete `app_monitor.yml` configuration with direct access enabled is shown below. The `routing` section is defined under `monitor-app`, at the same level as `environment` and `networks`.

```yaml
apps:

  monitor-app:
    uuid: OPENFACTORY-MONITOR
    image: ghcr.io/openfactoryio/monitor-app:<version>
    image_pull_policy: always
    environment:
      - LOG_LEVEL=${OPENFACTORY_MONITOR_LOG_LEVEL:-INFO}
      - SHDR_PROBE=true
      - OPCUA_PROBE=true
    routing:
      expose: true
      port: 4000
    networks:
      - factory-net
```

By default, the metrics endpoint is exposed at:

```text
http://<uuid>.<base-domain>/metrics
```

The hostname defaults to the lowercase form of the configured application UUID. The base domain is defined by `OPENFACTORY_BASE_DOMAIN` in the OpenFactory configuration (`openfactory.yml`).

For example, with the UUID `OPENFACTORY-MONITOR` and the base domain `openfactory.local`, the metrics endpoint may be accessed using:

```sh
curl http://openfactory-monitor.openfactory.local/metrics
```

A custom hostname may optionally be specified by adding `hostname: monitor` under `routing` in the configuration above, at the same level as `expose` and `port`. In this example, the endpoint is exposed at `http://monitor.openfactory.local/metrics` instead.

### Available Prometheus metrics

All application-specific metrics use the `openfactory_monitor_` prefix (namespace `openfactory`, subsystem `monitor`).

| Metric | Description |
| --- | --- |
| `openfactory_monitor_build_info` | Monitor version information. |
| `openfactory_monitor_deployed_assets` | Number of deployed assets. |
| `openfactory_monitor_available_assets` | Number of available assets. |
| `openfactory_monitor_unavailable_assets` | Number of unavailable assets. |
| `openfactory_monitor_asset_attribute_end_to_end_latency_seconds` | End-to-end application attribute latency. |
| `openfactory_monitor_asset_attribute_ingestion_latency_seconds` | Application attribute ingestion latency. |
| `openfactory_monitor_ksqldb_latency_seconds` | ksqlDB latency. |
| `openfactory_monitor_kafka_latency_seconds` | Kafka transport latency. |
| `openfactory_monitor_fan_out_layer_latency_seconds` | Asset fan-out layer latency. |
| `openfactory_monitor_shdr_end_to_end_latency_seconds` | SHDR end-to-end latency. |
| `openfactory_monitor_shdr_gateway_latency_seconds` | SHDR gateway latency. |
| `openfactory_monitor_shdr_kafka_latency_seconds` | SHDR Kafka transport latency. |
| `openfactory_monitor_opcua_end_to_end_latency_seconds` | OPC UA end-to-end latency. |
| `openfactory_monitor_opcua_gateway_latency_seconds` | OPC UA gateway latency. |
| `openfactory_monitor_opcua_kafka_latency_seconds` | OPC UA Kafka transport latency. |

Latency measurements are expressed in seconds and represent the arithmetic mean of the observations collected during each 15-second update period. If no new observations are received, the last reported latency value is retained. A zero or unchanged value does not necessarily indicate that a probe is healthy.

Application command latency is available as an OpenFactory asset attribute only.

## Prometheus recording rules

The repository also provides [`monitor_rules.yml`](monitor_rules.yml), containing recording rules for derived monitoring metrics. These rules are optional and are not required for automatic collection of the metrics exported by the monitor.

If the derived metrics are required and the rules are not already loaded, the file from the matching release must be made available to Prometheus and included in the existing `rule_files` configuration:

```yaml
rule_files:
  - monitor_rules.yml
```

The rules are evaluated every 15 seconds and attach the label `component="monitor"` to the recorded metrics.

The available derived metrics are listed below. Metrics exported by the application can be queried directly.

| Recording rule | Description |
| --- | --- |
| `openfactory_monitor:asset_availability_ratio` | Ratio of available to deployed assets (0–1). No data is recorded when no assets are deployed. |
| `openfactory_monitor:platform_latency_seconds` | Sum of Kafka and asset fan-out layer latency, in seconds. |

### Example dashboard queries

The following PromQL expressions may be used in Prometheus or in a Grafana dashboard connected to Prometheus:

| Panel | PromQL | Unit |
| --- | --- | --- |
| Asset availability | `100 * openfactory_monitor:asset_availability_ratio` | Percent (0–100) |
| Unavailable assets | `openfactory_monitor_unavailable_assets` | Count |
| Platform latency | `1000 * openfactory_monitor:platform_latency_seconds` | ms |
| Application end-to-end latency | `1000 * openfactory_monitor_asset_attribute_end_to_end_latency_seconds` | ms |
| SHDR end-to-end latency | `1000 * openfactory_monitor_shdr_end_to_end_latency_seconds` | ms |
| OPC UA end-to-end latency | `1000 * openfactory_monitor_opcua_end_to_end_latency_seconds` | ms |

The asset availability and platform latency queries require the recording rules described above. The SHDR and OPC UA panels are useful when the corresponding probes are enabled. Asset availability is undefined when there are no deployed assets.

## Troubleshooting

| Symptom | Recommended checks |
| --- | --- |
| Monitor does not start | The image tag should match the deployed OpenFactory release. Kafka and ksqlDB connectivity should be verified. |
| Direct access to the metrics endpoint fails | The optional routing configuration, application startup, hostname resolution, and the configured `OPENFACTORY_BASE_DOMAIN` should be verified. |
| Metrics are not collected by Prometheus | The OpenFactory service discovery and scraping configuration in the Prometheus deployment should be verified. |
| Connector latency is missing or unchanged | Probe activation, connector operation, and receipt of observations should be verified. |
| Negative or inconsistent latency | Clock synchronization across the OpenFactory deployment should be verified. |
| Recording rules have no data | Prometheus scraping of the monitor and loading of `monitor_rules.yml` should be verified. |

More detailed diagnostics may be obtained by enabling `DEBUG` logging.
