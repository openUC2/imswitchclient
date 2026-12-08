#!/usr/bin/env python
"""Connecting: `connect` finds the port and path, and a failed connection says why
and where ImSwitch answers instead."""

import os
import socket
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient.ImSwitchClient as mod  # noqa: E402
from imswitchclient.errors import ImSwitchConnectionError  # noqa: E402
from fake_imswitch import FakeImSwitch  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mod, "socketClient", lambda **kwargs: None)
    monkeypatch.delenv("IMSWITCH_API_URL", raising=False)
    with FakeImSwitch(routes={"PositionerController/getPositionerNames": ["Stage"]}) as fake:
        closed = free_port()
        # the usual places, as seen from this test: a closed port, then the fake
        monkeypatch.setattr(mod, "CANDIDATES", (("http", closed), ("http", fake.port)))
        fake.closed = closed
        yield fake


def test_connect_to_the_address_given(server):
    client = mod.connect(server.url)
    assert client.base_uri == f"http://127.0.0.1:{server.port}/imswitch/api"
    assert client._openapi["paths"]        # the description is fetched once and kept
    assert repr(client) == f"<ImSwitchClient {client.base_uri}>"


def test_connect_finds_the_port_of_a_bare_host(server):
    client = mod.connect("127.0.0.1")
    assert client.base_uri == f"http://127.0.0.1:{server.port}/imswitch/api"


def test_connect_finds_the_path(server):
    client = mod.connect(f"http://127.0.0.1:{server.port}/api")
    assert client.base_uri == f"http://127.0.0.1:{server.port}/imswitch/api"


def test_connect_uses_the_environment(server, monkeypatch):
    monkeypatch.setenv("IMSWITCH_API_URL", server.url)
    assert mod.connect().base_uri == server.url


def test_connect_lists_what_it_tried(server, monkeypatch):
    monkeypatch.setattr(mod, "CANDIDATES", (("http", server.closed),))
    with pytest.raises(ImSwitchConnectionError) as info:
        mod.connect(f"http://127.0.0.1:{server.closed}")
    text = str(info.value)
    assert "No ImSwitch found" in text and "connection refused" in text
    assert "Use the address you open ImSwitch with in the browser" in text
    assert isinstance(info.value, requests.ConnectionError)


def test_wrong_port_names_the_right_one(server):
    with pytest.raises(ImSwitchConnectionError) as info:
        mod.ImSwitchClient(f"http://127.0.0.1:{server.closed}/imswitch/api")
    e = info.value
    assert "connection refused" in str(e)
    assert e.found == server.url
    assert f"ImSwitch answers at {e.found}" in str(e)


def test_wrong_path_says_so(server):
    with pytest.raises(ImSwitchConnectionError) as info:
        mod.ImSwitchClient(f"http://127.0.0.1:{server.port}/api")
    assert "ImSwitch's API is not at this path" in str(info.value)
    assert info.value.found == server.url


def test_unknown_host_fails_fast_without_probing():
    with pytest.raises(ImSwitchConnectionError, match="host name is not known") as info:
        mod.connect("http://no-such-microscope.invalid")
    assert len(info.value.tried) == 1


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
