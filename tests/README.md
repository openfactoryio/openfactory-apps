# Tests

Unit tests are implemented using Python's standard `unittest` framework.
The test directory mirrors the application structure under `apps/`.
External services are mocked; a running OpenFactory deployment is not required.

## Test environment

### Dev Container

When the provided Dev Container is used, all required dependencies are
installed automatically during container creation.

No additional virtual environment or dependency installation is required.
VS Code is configured for automatic unit test discovery and execution
through its integrated Test Explorer.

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

## Run unit tests

All unit tests are executed from the repository root:

```sh
python -m unittest discover -v -s tests -p "test_*.py" -t .
```

Tests for an individual application may be executed by specifying the
corresponding test directory.

For example, the OpenFactory Monitor tests may be executed with:

```sh
python -m unittest discover -v -s tests/apps/monitor -p "test_*.py" -t .
```

## Continuous integration

All unit tests must pass before changes are committed.

Unit tests are automatically executed as part of the GitHub pull request
checks on Python 3.12, 3.13 and 3.14.
