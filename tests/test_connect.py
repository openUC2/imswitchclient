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


def test_connecting_asks_for_nothing_else(server):
    client = mod.ImSwitchClient(server.url)
    assert server.calls == []                   # only the API description was read
    assert client.positionersManager.allStageNames == ["Stage"]   # asked on first use
    assert client.positionersManager.allStageNames == ["Stage"]
    assert [c[1] for c in server.calls] == ["PositionerController/getPositionerNames"]


def test_socket_opens_on_first_use_and_keeps_the_newest_images(server, monkeypatch):
    import types
    import imswitchclient.socketClient as socket_module

    class FakeSio:
        connected = True

        def __init__(self, **kwargs):
            self.handlers = {}

        def on(self, name, handler):
            self.handlers[name] = handler

        def connect(self, url, **kwargs):
            self.url = url

        def disconnect(self):
            self.connected = False

    monkeypatch.setitem(sys.modules, "socketio", types.SimpleNamespace(Client=FakeSio))
    monkeypatch.setattr(mod, "socketClient", socket_module.socketClient)
    with mod.ImSwitchClient(server.url) as client:
        assert client._socket is None
        sock = client.socketClient
        assert sock.sio.url == f"http://127.0.0.1:{server.port}"
        for i in range(250):
            sock.sio.handlers["sigUpdateImage"]({"i": i})
        assert len(sock.images) == socket_module.MAX_IMAGES
        assert sock.get_images()[-1] == {"i": 249}
        # current servers: MessagePack 'frame' events with a base64 JPEG, acknowledged
        import base64, io, msgpack
        import numpy as np
        import PIL.Image
        acks = []
        sock.sio.emit = lambda event, data: acks.append((event, data))
        buf = io.BytesIO()
        PIL.Image.fromarray(np.full((4, 6), 200, np.uint8)).save(buf, format="JPEG")
        sock.sio.handlers["frame"](msgpack.packb({
            "metadata": {"frame_id": 7, "detector_name": "Andor"},
            "image": base64.b64encode(buf.getvalue()).decode()}, use_bin_type=True))
        assert acks == [("frame_ack", {"frame_id": 7})]
        assert sock.latest_frame().shape == (4, 6)
    assert not sock.sio.connected               # closed with the client


def test_every_import_style_gives_a_client(server):
    import imswitchclient
    from imswitchclient import ImSwitchClient as from_package       # the module, callable
    from imswitchclient.ImSwitchClient import ImSwitchClient as cls
    import imswitchclient.ImSwitchClient as imc
    for make in (from_package, cls, imc.ImSwitchClient, imswitchclient.connect):
        assert isinstance(make(server.url), cls)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
