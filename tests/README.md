# Tests

Python unit tests are implemented using Python's standard `unittest` framework.
Prometheus recording rules are tested using the native Prometheus `promtool` utility.
The test directory mirrors the application structure under `apps/`.
External services are mocked in Python unit tests, and recording rules are
evaluated using synthetic time-series data. A running OpenFactory deployment
is not required.

## Test environment

### Dev Container

When the provided Dev Container is used, all required Python dependencies are
installed automatically during container creation.

No additional virtual environment or Python dependency installation is required.
VS Code is configured for automatic unit test discovery and execution
through its integrated Test Explorer.

Docker is provided by the Dev Container and is used to execute the Prometheus
recording rule tests.

### Standalone development environment

For development outside the Dev Container, a virtual environment is
recommended. The development dependencies are installed from the
repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

A working Docker installation is also required to execute the Prometheus
recording rule tests. No separate installation of Prometheus or `promtool`
is required.

## Run unit tests

All Python unit tests are executed from the repository root:

```sh
python -m unittest discover -v -s tests -p "test_*.py" -t .
```

Tests for an individual application may be executed by specifying the
corresponding test directory.

For example, the OpenFactory Monitor tests may be executed with:

```sh
python -m unittest discover -v -s tests/apps/monitor -p "test_*.py" -t .
```

## Run Prometheus recording rule tests

The OpenFactory Monitor recording rule tests are executed from the
repository root:

```sh
bash tests/apps/monitor/run_prometheus_tests.sh
```

The script uses `promtool` from the official Prometheus Docker image
(`prom/prometheus:latest`) to validate the recording rules defined in
`apps/monitor/monitor_rules.yml` and execute the tests defined in
`tests/apps/monitor/test_monitor_rules.yml`.

A running Prometheus server is not required. The script returns a non-zero
exit code if rule validation or test execution fails.

## Continuous integration

All tests must pass before changes are committed.

Python unit tests are automatically executed as part of the GitHub pull request
checks on Python 3.12, 3.13 and 3.14.

Prometheus recording rule tests are executed in a separate GitHub Actions
workflow using the same script as for local testing, independently of the
Python version matrix.
