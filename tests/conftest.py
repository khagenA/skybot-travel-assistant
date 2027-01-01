"""Prevent provider calls in CI, even if a test accidentally constructs a real SDK client."""

import socket

import pytest

from app.debug import LOGGER


@pytest.fixture(autouse=True)
def isolate_app_logging(monkeypatch):
    monkeypatch.setattr(LOGGER, "handlers", [])
    monkeypatch.setattr(LOGGER, "propagate", True)
    monkeypatch.setattr(LOGGER, "level", 0)


@pytest.fixture(autouse=True)
def offline_network(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    connect = socket.socket.connect
    connect_ex = socket.socket.connect_ex
    resolve = socket.getaddrinfo
    loopback = {"localhost", "127.0.0.1", "::1", None}

    def restricted_connect(sock, address):
        if isinstance(address, tuple) and address[0] not in loopback:
            raise AssertionError("External socket in offline test")
        return connect(sock, address)

    def restricted_connect_ex(sock, address):
        if isinstance(address, tuple) and address[0] not in loopback:
            raise AssertionError("External socket in offline test")
        return connect_ex(sock, address)

    def restricted_resolve(host, *args, **kwargs):
        if host not in loopback:
            raise AssertionError("External DNS lookup in offline test")
        return resolve(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", restricted_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", restricted_connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", restricted_resolve)
