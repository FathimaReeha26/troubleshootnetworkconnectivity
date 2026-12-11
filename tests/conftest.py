"""Shared pytest configuration and fixtures."""

import socket
import pytest


def _is_online(timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=timeout):
            return True
    except OSError:
        return False


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip integration tests automatically when offline."""
    if not any("integration" in item.keywords for item in items):
        return
    if not _is_online():
        skip_offline = pytest.mark.skip(reason="Offline: skipping live integration test")
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip_offline)
