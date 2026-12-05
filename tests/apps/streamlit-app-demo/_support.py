""" Shared fixtures for the Streamlit demo unit tests. """

from importlib import import_module
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from prometheus_client import CollectorRegistry
from openfactory.kafka import KSQLDBClient


# import_module supports the existing hyphenated application directory name.
# Use the qualified module name to avoid collisions with other applications.
demo_app = import_module("apps.streamlit-app-demo.src.app")


def create_test_app(
    test_case: TestCase,
    *,
    metrics_registry: CollectorRegistry | None = None,
) -> demo_app.DemoStreamlitApp:
    """
    Create an isolated machine without starting OpenFactory or Streamlit services.

    Args:
        test_case: Test case owning the fixture and its cleanup callbacks.
        metrics_registry: Registry to expose to the caller for metric assertions.
            A fresh registry is created when omitted.

    Returns:
        DemoStreamlitApp: Real application instance using local asset attributes
            and an independent Prometheus collector registry.
    """
    # Preserve test-runner variables (e.g. VS Code's TEST_RUN_PIPE).
    # Override only the OpenFactory deployment settings used by the fixture.
    environment = patch.dict("os.environ", {
        "APP_UUID": "TEST-STREAMLIT-DEMO",
        "SWARM_REPLICAS": "1",
        "STORAGE": "",
    })
    environment.start()
    test_case.addCleanup(environment.stop)

    if metrics_registry is None:
        metrics_registry = CollectorRegistry()

    # The framework registers process signal handlers even in test mode.
    with patch("openfactory.apps.ofaapp.signal.signal"), \
            patch("openfactory.apps.ofaapp.configure_logger", return_value=Mock()), \
            patch.object(demo_app.DemoStreamlitApp, "create_streamlit_app", return_value=Mock()):
        return demo_app.DemoStreamlitApp(
            ksqlClient=Mock(spec=KSQLDBClient),
            bootstrap_servers="mock-kafka:9092",
            asset_router_url="http://mock-router",
            script_path=Path(demo_app.__file__).with_name("dashboard.py"),
            metrics_registry=metrics_registry,
            test_mode=True,
        )
