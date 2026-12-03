# Tests

Unit tests are implemented using Python's standard `unittest` framework.
The test directory mirrors the application structure under `apps/`.
External services are mocked; a running OpenFactory deployment is not required.

## Test environment

A virtual environment is created and the development dependencies are installed
from the repository root:

```sh
python3 -m venv venv/testenv
source venv/testenv/bin/activate
python -m pip install --upgrade pip
pip install ".[dev]"
```

## Run unit tests

All unit tests are executed from the repository root:

```sh
python -m unittest discover -v -s tests -p "test_*.py" -t .
```

Only the Monitor tests may be executed with:

```sh
python -m unittest discover -v -s tests/apps/monitor -p "test_*.py" -t .
```

All tests must pass before changes are committed. Unit tests are also executed
as part of the GitHub pull request checks on Python 3.12, 3.13 and 3.14.
