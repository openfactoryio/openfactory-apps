# OpenFactory Streamlit Demo App

The OpenFactory Streamlit Demo App simulates an industrial production machine and provides an interactive web dashboard for monitoring and control. It demonstrates how an OpenFactory application can publish live machine data, expose callable methods, provide an operator interface and export Prometheus metrics.

No physical machine is required. The application is intended for demonstrations, educational use and testing OpenFactory deployments.

## Deployment

The application is intended to be distributed as a ready-to-use Docker image through the GitHub Container Registry (`ghcr.io/openfactoryio/streamlit-app-demo`). Cloning the repository or building the image is not required once the corresponding release image is available.

A running OpenFactory deployment and an OpenFactory CLI (`ofa`) configured to access it are required.

### Dashboard access prerequisites

The Streamlit dashboard is served by an HTTP server running inside the application container. To access the dashboard from a browser outside the Docker network, the application must be made accessible to that browser.

The deployment example below uses OpenFactory's HTTP routing mechanism, which relies on **Traefik** as a reverse proxy. A running Traefik service configured for OpenFactory is therefore required for this example. Traefik and the application must share a Docker network (typically `factory-net`), and the dashboard hostname must resolve to the Docker host from the machine running the browser.

Traefik is not deployed by the application configuration. For details on setting up Traefik, configuring the base domain and resolving application hostnames, see the OpenFactory [Application Routing & Networking](https://github.com/openfactoryio/openfactory-core/blob/v0.6.8rc1/docs/guide/applications/routing.rst) guide.

### 1. Application configuration

Save the following configuration as `app_streamlit.yml`. It includes HTTP routing to make the dashboard accessible through Traefik.

```yaml
apps:

  streamlit-app:
    uuid: DEMO-STREAMLIT-APP
    image: ghcr.io/openfactoryio/streamlit-app-demo:<version>
    image_pull_policy: always
    environment:
      - LOG_LEVEL=${STREAMLIT_DEMO_APP_LOG_LEVEL:-DEBUG}
      - METRICS_ENDPOINT=${STREAMLIT_DEMO_APP_METRICS_ENDPOINT:-/metrics}
    routing:
      expose: true
      port: 4000
    networks:
      - factory-net
```

> **Important:** Replace `<version>` with an available release tag matching the deployed OpenFactory version before deploying the application.

The asset UUID `DEMO-STREAMLIT-APP` is used throughout this README as an example. Any valid, unique asset UUID suitable for the OpenFactory deployment may be assigned through the `uuid` field in the application configuration.

The `routing` section is defined under `streamlit-app`, at the same level as `environment` and `networks`:

- `expose: true` instructs OpenFactory to generate the Traefik routing configuration for the application.
- `port: 4000` specifies the internal HTTP port of the application. OpenFactory sets the `PORT` environment variable accordingly. Traefik forwards requests to that port; port 4000 is not published on the Docker host.

The Docker network specified under `networks` must already exist and must be accessible to Traefik for dashboard access. Prometheus must also be able to reach the application over the Docker network if metrics are to be collected. Adjust `factory-net` as appropriate for the deployment.

The `routing` section is not required to run the application or collect its Prometheus metrics. It is included in this example because browser access to the dashboard is a central feature of the demo. If another HTTP access mechanism is provided by the deployment, or if the application is used without a browser, the section may be omitted. The application still serves HTTP on its internal port (4000 by default), but OpenFactory does not create a Traefik route for it.

Further details on the application YAML format are provided in the OpenFactory [Application Definition](https://github.com/openfactoryio/openfactory-core/blob/v0.6.8rc1/docs/guide/applications/definition.rst) guide.

### 2. Application deployment

Deploy the application using the OpenFactory deployment tool:

```sh
ofa app up app_streamlit.yml
```

OpenFactory pulls the specified image and deploys the application. The simulation starts automatically with the machine stopped. Production starts only when the machine is started by an operator or an OpenFactory command.

### 3. Accessing the dashboard

With the routing configuration above, OpenFactory generates a canonical hostname from the normalized application UUID and the configured base domain:

```text
http://<uuid>.<base-domain>/
```

The base domain is defined by `OPENFACTORY_BASE_DOMAIN` in the OpenFactory configuration (`openfactory.yml`) or deployment environment. For example, with the UUID `DEMO-STREAMLIT-APP` and the base domain `openfactory.local`, the dashboard URL is:

```text
http://demo-streamlit-app.openfactory.local/
```

Before opening this URL, ensure that the hostname resolves to the Docker host running the Traefik HTTP entrypoint. This can be configured through DNS or through the hosts file of the machine running the browser. For example, if the Docker host IP address is `192.168.0.100`, the following hosts-file entry can be used:

```text
192.168.0.100 demo-streamlit-app.openfactory.local
```

Replace the example IP address and domain with those of the actual deployment. Traefik uses the HTTP hostname to route browser requests to the correct application container. The browser connects to the Traefik entrypoint, not directly to port 4000.

Open the dashboard URL in a browser. If HTTPS has been configured for the application route, use the corresponding HTTPS URL.

#### Optional hostname alias

A custom hostname alias may optionally be specified by adding `hostname` under `routing` in the application configuration, at the same level as `expose` and `port`:

```yaml
    routing:
      expose: true
      port: 4000
      hostname: streamlit-demo
```

With the example base domain, the dashboard can then also be accessed at `http://streamlit-demo.openfactory.local/`, provided the alias resolves to the Docker host. The canonical hostname `demo-streamlit-app.openfactory.local` remains available; the alias does not replace it.

The dashboard provides machine control as well as monitoring. Restrict access to authorized operators and use appropriate network security, authentication and TLS for the deployment. Enabling routing does not itself configure authentication.

### 4. Removing the application

```sh
ofa app down app_streamlit.yml
```

## Using the dashboard

### Monitoring & Control

The **Monitoring & Control** tab shows the machine status, current temperature, production count, nominal production rate and operating temperature setpoint. The temperature and production charts are refreshed every second and retain up to 60 measurements from the current browser session.

The operator controls are:

| Control | Description |
| --- | --- |
| Start machine | Start production. Disabled while the machine is running. |
| Stop machine | Stop production and allow the machine to cool. Disabled while the machine is stopped. |
| Reset counter | Reset the displayed production count without changing the machine operating state. |

The machine continues operating when the dashboard is closed. All browser sessions control the same machine instance; chart history is specific to each session.

### Machine Settings

The **Machine Settings** tab displays the currently applied thermal settings and provides independent controls for changing them.

| Parameter | Default | Valid values |
| --- | --- | --- |
| Operating temperature | 60 °C | Finite values greater than or equal to 20 °C |
| Heating rate | 8 °C/s | Finite values greater than or equal to 0.01 °C/s |
| Cooling rate | 5 °C/s | Finite values greater than or equal to 0.01 °C/s |

Enter a new value and select the corresponding **Apply** button to update that parameter. Settings may be changed while the machine is running.

**Load current settings** copies the currently applied values into the input fields. **Load default settings** copies the default values into the input fields. Neither button changes the machine settings until the corresponding Apply button is selected.

Changes made through remote OpenFactory methods are reflected in the live settings display without overwriting unsubmitted operator input.

The sidebar provides the asset UUID, application version, manufacturer, license and OpenFactory version.

## Machine simulation

The application starts with the machine stopped, at an ambient temperature of 20 °C and with a production count of zero.

When the machine is running, it produces one part per simulation cycle (nominally one part per second, or 60 parts per minute), including during heating. Its temperature approaches the configured operating setpoint. Within the operating band, the simulation selects random temperature targets up to 5 °C above or below the setpoint, subject to the ambient temperature lower limit and the configured heating and cooling rates.

When the machine is stopped, production ceases and its temperature gradually returns to ambient temperature. A new setpoint is approached during operation using the configured thermal rates rather than changing the measured temperature immediately.

The simulation interval is one second. Machine settings and production state are maintained in memory and return to their initial values when the application process restarts.

## Configuration

| Setting | Description |
| --- | --- |
| `STREAMLIT_DEMO_APP_LOG_LEVEL` | Optional environment variable used by the example deployment configuration to set the application log level (default: `DEBUG`). |
| `STREAMLIT_DEMO_APP_METRICS_ENDPOINT` | Optional environment variable used by the example deployment configuration to set the Prometheus endpoint path (default: `/metrics`). |

These variables are mapped to `LOG_LEVEL` and `METRICS_ENDPOINT`, respectively, in the application configuration. If `LOG_LEVEL` is not supplied to the application, its internal default is `INFO`.

For example, to deploy with `INFO` logging:

```sh
STREAMLIT_DEMO_APP_LOG_LEVEL=INFO ofa app up app_streamlit.yml
```

## Accessing machine data and controls

### OpenFactory asset attributes

Machine data is available through the asset UUID configured at deployment (`DEMO-STREAMLIT-APP` in this example), using the usual OpenFactory asset access mechanisms.

| Attribute | Type | Description |
| --- | --- | --- |
| `status` | Events | Machine operating state (`RUNNING` or `STOPPED`). |
| `temperature` | Samples | Current machine temperature in °C. |
| `counter` | Samples | Number of parts produced since startup or the last operator reset. |
| `operating_temperature` | Samples | Configured temperature setpoint in °C. |
| `heating_rate` | Samples | Maximum temperature increase in °C/s. |
| `cooling_rate` | Samples | Maximum temperature decrease in °C/s. |

### OpenFactory methods

The same operations available from the dashboard can be invoked remotely through the standard OpenFactory method interface.

| Method | Arguments | Description |
| --- | --- | --- |
| `start_machine` | None | Start production. |
| `stop_machine` | None | Stop production. |
| `reset_counter` | None | Reset the operator production counter. |
| `set_operating_temperature` | `temperature` (float) | Change the operating temperature setpoint in °C. |
| `set_heating_rate` | `rate` (float) | Change the heating rate in °C/s. |
| `set_cooling_rate` | `rate` (float) | Change the cooling rate in °C/s. |

The parameter limits are the same as those documented under Machine Settings. Remote method calls and dashboard controls operate on the same machine. The dashboard reflects the resulting state changes automatically.

## Prometheus

The application exposes Prometheus metrics on the same HTTP server as the dashboard. The default endpoint is `/metrics`.

In a local Docker deployment, OpenFactory application metrics collection can discover and scrape the application when the corresponding Prometheus service discovery configuration is enabled. No application-specific static scrape target is required in that configuration. For other deployment modes, ensure that the metrics discovery configuration and any required service metadata are configured appropriately.

### Direct access to the metrics endpoint

With the example routing configuration and base domain `openfactory.local`, the endpoint may be inspected using:

```sh
curl http://demo-streamlit-app.openfactory.local/metrics
```

The optional hostname alias may also be used if configured and resolvable. If a custom metrics endpoint is configured, use that path instead. Direct access through Traefik is not required for Prometheus scraping over the application network.

### Available Prometheus metrics

| Metric | Type | Description |
| --- | --- | --- |
| `demo_machine_parts_produced_total` | Counter | Cumulative number of parts produced since the application process started. |
| `demo_machine_temperature_celsius` | Gauge | Current machine temperature in °C. |
| `demo_machine_running` | Gauge | Machine operating state (1 when running, 0 when stopped). |

The cumulative Prometheus counter is not reset by the **Reset counter** control or the `reset_counter` OpenFactory method. This allows production rates to be calculated independently of operator counter resets. The cumulative counter resets on process restart.

### Example dashboard queries

The following PromQL expressions may be used in Prometheus or in a Grafana dashboard connected to Prometheus:

| Panel | PromQL | Unit |
| --- | --- | --- |
| Machine temperature | `demo_machine_temperature_celsius` | °C |
| Machine operating state | `demo_machine_running` | 0 or 1 |
| Cumulative production | `demo_machine_parts_produced_total` | Parts |
| Recent production rate | `60 * rate(demo_machine_parts_produced_total[1m])` | Parts/min |

The production rate query estimates the recent observed production rate, which may differ from the nominal rate displayed in the Streamlit dashboard. Choose a rate window appropriate to the Prometheus scrape interval; extend the window if there are too few samples. If multiple machines are deployed, select the desired time series using the labels provided by the deployment.

## Example demonstration

1. Open the dashboard and start the machine. Observe the increasing production count and temperature.
2. Open **Machine Settings**, enter an operating temperature of 80 °C and apply it. Return to **Monitoring & Control** to observe the temperature approaching the new setpoint.
3. Change the cooling rate to 10 °C/s, then stop the machine. Observe the temperature returning to ambient temperature while the production count remains unchanged.
4. Reset the production count. Compare the dashboard count with the cumulative Prometheus counter, which is unaffected by the reset.
5. Optionally, invoke one of the OpenFactory methods remotely and observe the corresponding change in the dashboard.

## Troubleshooting

| Symptom | Recommended checks |
| --- | --- |
| Application does not start | Verify the image tag, image availability and OpenFactory connectivity. Inspect the application logs. |
| Dashboard cannot be accessed | Verify application startup, the Traefik service and routing configuration, the shared Docker network, hostname resolution and `OPENFACTORY_BASE_DOMAIN`. See the OpenFactory Application Routing & Networking guide. |
| Machine does not produce parts | Verify that the machine is running. It starts in the stopped state. |
| A changed setting is not applied | Verify the value is within the permitted range and select its Apply button. Loading settings alone does not apply them. |
| Metrics are not collected by Prometheus | Verify the metrics endpoint, application network connectivity and OpenFactory metrics discovery configuration. |
| Prometheus production count differs from the dashboard | The Prometheus counter accumulates production since startup, whereas the dashboard counter may be reset by the operator. |

More detailed diagnostics can be obtained by enabling `DEBUG` logging.
