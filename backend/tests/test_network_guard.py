import socket

import pytest


def test_dns_lookups_are_blocked() -> None:
    with pytest.raises(RuntimeError, match="blocked in tests"):
        socket.create_connection(("example.com", 80), timeout=1)


def test_direct_connections_are_blocked() -> None:
    with socket.socket() as s, pytest.raises(RuntimeError, match="blocked in tests"):
        s.connect(("192.0.2.1", 80))
