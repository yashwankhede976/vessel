"""Shared pytest fixtures."""
import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Throttle counters live in the cache; isolate every test from the others."""
    cache.clear()
    yield
    cache.clear()
