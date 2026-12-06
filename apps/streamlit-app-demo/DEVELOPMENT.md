# Developing the OpenFactory Streamlit Demo App

This document is intended for developers maintaining the application. For deployment and usage of the released image, see the [user documentation](README.md).

## Source code organization

| File | Responsibility |
| --- | --- |
| `src/main.py` | Application entry point. |
| `src/app.py` | OpenFactory attributes and methods, machine simulation, shared machine state, Prometheus metrics and application initialization. |
| `src/dashboard.py` | Streamlit monitoring, control, settings and per-session measurement history. |
| `Dockerfile` | Build the application container image. |
| `app_streamlit.yml` | Application deployment configuration. |

The application uses `OpenFactoryStreamlitApp`. The shared instance is initialized in the main thread by `main()` before the embedded Streamlit server starts. The dashboard retrieves that instance through `get_app()`; Streamlit reruns must not create additional OpenFactory application instances. Start the application through `src/main.py`, not through `streamlit run`.

The immutable `MachineState` is the authoritative machine state. A lock protects state changes made by the simulation, browser sessions and remote OpenFactory commands. Use `machine_snapshot()` to obtain a consistent view of the machine rather than relying on potentially delayed asset telemetry. Streamlit session state is reserved for browser-specific data, such as chart history and unsubmitted settings.

For framework details, see the [OpenFactory Core repository](https://github.com/openfactoryio/openfactory-core).

## Local image development

From the repository root, build the image using the application directory as the Docker build context:

```sh
cd apps/streamlit-app-demo
docker build -t demo-streamlit-app .
```

The Dockerfile defaults to the `main` branch of OpenFactory Core (`OFA_VERSION=main`). To build against a specific compatible Core release, pass its tag explicitly, for example:

```sh
docker build --build-arg OFA_VERSION=v0.6.8rc1 -t demo-streamlit-app .
```

For local testing, use a development copy of `app_streamlit.yml` (for example, `app_streamlit_dev.yml`) with the following image settings in the application definition:

```yaml
image: demo-streamlit-app
image_pull_policy: missing
```

The locally built image must be available on the Docker node where the application is deployed. Keep the environment, routing and network configuration appropriate for the development deployment; see the [dashboard access prerequisites](README.md#dashboard-access-prerequisites) in the user documentation.

Deploy and remove the development application using the same configuration file:

```sh
ofa app up app_streamlit_dev.yml
ofa app down app_streamlit_dev.yml
```

Do not deploy a second instance with an asset UUID already in use. Do not commit local deployment overrides.

## Unit tests and linting

From the repository root, install the project and its development dependencies if not already installed in the development environment:

```sh
python -m pip install -e ".[dev]"
```

Run the Streamlit demo unit tests only:

```sh
python -m unittest discover -v -s tests/apps/streamlit-app-demo -p "test_*.py" -t .
```

Before submitting changes, run the repository-wide checks used by CI:

```sh
python -m unittest discover -v -s tests -p "test_*.py" -t .
python -m flake8 .
```

The application tests use OpenFactory test mode, isolated Prometheus registries and mocked Streamlit interactions. They do not require a running OpenFactory deployment or browser. Keep environment overrides scoped and preserve test-runner environment variables. Avoid `unittest.subTest()` because of the observed VS Code test-runner compatibility issue.

Deployment, HTTP routing, live OpenFactory commands and actual Prometheus scraping are integration-test concerns, not application unit tests.
