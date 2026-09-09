"""Shared fixtures. Every test gets its own store under tmp_path."""
from __future__ import annotations

import pytest

from tcat_tool.sdk.store import LocalStore


@pytest.fixture
def store(tmp_path) -> LocalStore:
    return LocalStore(tmp_path / "store", site="test-site")
