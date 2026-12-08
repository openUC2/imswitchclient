#!/usr/bin/env python
"""The HTTP layer against a real (fake) server: errors carry the server's reason,
a 404 says whether the controller or the function is missing."""

import os
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient.ImSwitchClient as mod  # noqa: E402
from imswitchclient.errors import ImSwitchError  # noqa: E402
from imswitchclient.aufgabenManager import AufgabenError  # noqa: E402
from fake_imswitch import FakeImSwitch, Raw  # noqa: E402


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mod, "socketClient", lambda **kwargs: None)
    with FakeImSwitch(routes={
        "PositionerController/getPositionerNames": ["ESP32Stage"],
        "LaserController/getLaserNames": ["LASER1"],
        "LaserController/setLaserValue": lambda p, b: (
            p if p["laserName"] == "LASER1" else (500, {"detail": f"No laser {p['laserName']!r}"})),
        "LaserController/getLaserValue": (500, Raw("Internal Server Error", "text/plain")),
        "SettingsController/setDetectorExposureTime": (422, {"detail": [
            {"type": "float_parsing", "loc": ["query", "exposureTime"],
             "msg": "Input should be a valid number", "input": "fast"}]}),
    }) as fake:
        yield fake


def test_success_returns_json(server):
    client = mod.ImSwitchClient(server.url)
    assert client.lasersManager.getLaserNames() == ["LASER1"]
    assert client.lasersManager.setLaserValue("LASER1", 10) == {"laserName": "LASER1", "value": "10"}


def test_server_reason_is_in_the_message(server):
    client = mod.ImSwitchClient(server.url)
    with pytest.raises(ImSwitchError) as info:
        client.lasersManager.setLaserValue("NOPE", 10)
    e = info.value
    assert isinstance(e, requests.HTTPError)        # old except-clauses keep working
    assert e.status == 500 and e.response.status_code == 500
    assert e.endpoint == "LaserController/setLaserValue"
    assert e.detail == "No laser 'NOPE'"
    assert "LaserController/setLaserValue: HTTP 500" in str(e) and "No laser 'NOPE'" in str(e)


def test_no_reason_says_so(server):
    client = mod.ImSwitchClient(server.url)
    with pytest.raises(ImSwitchError, match="gave no reason"):
        client.lasersManager.getLaserValue("LASER1")


def test_invalid_arguments_name_the_argument(server):
    client = mod.ImSwitchClient(server.url)
    with pytest.raises(ImSwitchError, match="exposureTime: Input should be a valid number"):
        client.settingsManager.setDetectorExposureTime("Andor", "fast")


def test_missing_controller_and_function(server):
    client = mod.ImSwitchClient(server.url)
    with pytest.raises(ImSwitchError, match="This ImSwitch has no HistoScanController"):
        client.histoscanManager.stopHistoScan()
    with pytest.raises(ImSwitchError, match="did you mean getLaserNames"):
        client.get_json("/LaserController/getLaserNamez")


def test_aufgaben_error_is_an_imswitch_error(server):
    server.routes["AufgabenController/listAufgabenMacros"] = [
        {"name": "x", "title": "X", "description": "", "parameters": {}}]
    server.routes["AufgabenController/runAufgabenMacro"] = (409, {"detail": "busy: recording"})
    client = mod.ImSwitchClient(server.url)
    with pytest.raises(AufgabenError) as info:
        client.aufgabenManager.runMacro("x", wait=False)
    assert isinstance(info.value, ImSwitchError) and isinstance(info.value, RuntimeError)
    assert info.value.status == 409 and "busy: recording" in str(info.value)


def test_timeouts():
    assert mod._timeouts(300) == (mod.CONNECT_TIMEOUT, 300)
    assert mod._timeouts(1) == (1, 1)
    assert mod._timeouts((2, 3)) == (2, 3)
    assert mod._timeouts(None) == (mod.CONNECT_TIMEOUT, None)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
