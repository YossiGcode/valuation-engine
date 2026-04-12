import pytest


def pytest_collection_modifyitems(config, items):
    try:
        integration_enabled = config.getoption("--integration")
    except Exception:
        integration_enabled = False

    if not integration_enabled:
        skip_integration = pytest.mark.skip(reason="Pass --integration to run")
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip_integration)
