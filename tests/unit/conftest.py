"""Pytest configuration for unit tests."""

import sys
from pathlib import Path

import pytest

# Add the src directory to Python path
src_path = Path(__file__).parent.parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset global singletons before each test."""
    # Import here to avoid issues
    import mcp_kanka.operations
    import mcp_kanka.service

    # Reset before test
    mcp_kanka.service._service = None
    mcp_kanka.operations._operations = None

    yield

    # Reset after test
    mcp_kanka.service._service = None
    mcp_kanka.operations._operations = None


@pytest.fixture(autouse=True)
def default_safety_env(monkeypatch):
    """Run the existing tests with deleting enabled and no other restriction.

    The server ships with deleting switched off (KANKA_ALLOW_DELETE unset);
    tests/unit/test_safety.py covers that default explicitly.
    """
    monkeypatch.setenv("KANKA_ALLOW_DELETE", "1")
    monkeypatch.delenv("KANKA_CAMPAIGN_ALLOWLIST", raising=False)
    monkeypatch.delenv("KANKA_CONFIRM_WRITES", raising=False)
