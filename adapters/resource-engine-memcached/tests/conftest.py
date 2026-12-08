"""Fixtures for Memcached (see compose.emulators.yaml, port 11212)."""

from __future__ import annotations

import os
import socket

import pytest

HOST = os.getenv("MEMCACHED_HOST", "127.0.0.1")
PORT = int(os.getenv("MEMCACHED_PORT", "11212"))


def _up() -> bool:
    try:
        with socket.create_connection((HOST, PORT), timeout=1):
            return True
    except OSError:
        return False


def pytest_collection_modifyitems(config, items):
    selected = [
        i for i in items if (m := i.get_closest_marker("emulator")) and m.args[:1] == ("memcached",)
    ]
    if not selected or _up():
        return
    skip = pytest.mark.skip(reason=f"Memcached not reachable on {HOST}:{PORT}")
    for item in selected:
        item.add_marker(skip)


@pytest.fixture
async def client():
    import emcache

    memcached = await emcache.create_client([emcache.MemcachedHostAddress(HOST, PORT)])
    yield memcached
    await memcached.close()
