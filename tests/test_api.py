#!/usr/bin/env python
"""`client.api`: functions built from the server's API description."""

import inspect
import io
import os
import sys

import numpy as np
import PIL.Image
import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient.ImSwitchClient as mod  # noqa: E402
from fake_imswitch import FakeImSwitch, Raw  # noqa: E402


def png(array):
    buf = io.BytesIO()
    PIL.Image.fromarray(array).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mod, "socketClient", lambda **kwargs: None)
    with FakeImSwitch(routes={
        "PositionerController/getPositionerNames": ["Stage"],
        "PositionerController/movePositioner": lambda p, b: p,
        "LaserController/setLaserValue": lambda p, b: p,
        "AufgabenController/runAufgabenMacro": lambda p, b: {"run_id": "r1", "body": b},
        "AufgabenController/saveAufgabenJob": lambda p, b: b,
        "LiveViewController/startLiveView": lambda p, b: {"query": p, "body": b},
        "RecordingController/snapNumpyToFastAPI": Raw(png(np.arange(12, dtype=np.uint8).reshape(3, 4)),
                                                      "image/png"),
        "FileManager/download/a/b.tif": Raw("file", "text/plain"),
        "version": {"version": "v2.1"},
    }) as fake:
        fake.client = mod.ImSwitchClient(fake.url)
        yield fake


def test_controllers_and_functions_are_attributes(server):
    api = server.client.api
    assert "LaserController" in dir(api) and "setLaserValue" in dir(api.LaserController)
    assert "8 controllers" in repr(api) and "and: version()" in repr(api)
    assert "setLaserValue(laserName=None, value=None)" in repr(api.LaserController)
    assert api["LaserController.setLaserValue"] is api.LaserController.setLaserValue


def test_signature_and_help_come_from_the_server(server):
    fn = server.client.api.PositionerController.movePositioner
    assert str(inspect.signature(fn)) == ("(positionerName=None, axis='X', dist=None, "
                                          "isAbsolute=False, isBlocking=False, speed=None)")
    assert "Moves the specified positioner axis" in fn.__doc__
    assert "isAbsolute : bool, default False" in fn.__doc__
    assert f"GET {server.url}/PositionerController/movePositioner" in fn.__doc__
    assert fn.endpoint == "PositionerController/movePositioner"


def test_only_the_arguments_given_are_sent(server):
    answer = server.client.api.PositionerController.movePositioner(dist=5, isBlocking=True)
    assert answer == {"dist": "5", "isBlocking": "true"}
    server.client.api.LaserController.setLaserValue("LASER1", 3)        # positional
    assert server.last("LaserController/setLaserValue")[2] == {"laserName": "LASER1", "value": "3"}


def test_wrong_arguments_fail_before_sending(server):
    api = server.client.api
    with pytest.raises(TypeError, match="did you mean 'dist'"):
        api.PositionerController.movePositioner(distance=5)
    with pytest.raises(TypeError, match="missing a required argument: 'detectorName'"):
        api.SettingsController.setDetectorExposureTime(exposureTime=10)
    assert not [c for c in server.calls if c[1] != "PositionerController/getPositionerNames"]


def test_bodies(server):
    api = server.client.api
    # a pydantic model: its fields are keyword arguments
    assert str(inspect.signature(api.AufgabenController.runAufgabenMacro)) == \
        "(name, parameters={}, confirmed=False)"
    out = api.AufgabenController.runAufgabenMacro("Shutter", parameters={"position": "beta"})
    assert out["body"] == {"name": "Shutter", "parameters": {"position": "beta"}}
    # a plain dict body is one argument, named as on the server
    assert api.AufgabenController.saveAufgabenJob(job={"name": "j"}) == {"name": "j"}
    # query arguments and a body together
    out = api.LiveViewController.startLiveView(detectorName="Cam", params={"quality": 80})
    assert out == {"query": {"detectorName": "Cam"}, "body": {"quality": 80}}


def test_images_paths_and_general_functions(server):
    api = server.client.api
    image = api.RecordingController.snapNumpyToFastAPI()
    assert image.shape == (3, 4) and image[2, 3] == 11
    assert api.FileManager.download(path="a/b.tif") == "file"
    assert "download" in dir(api.FileManager)           # not shadowed by /api/FileManager
    assert api.version() == {"version": "v2.1"}


def test_missing_names_explain_themselves(server):
    api = server.client.api
    with pytest.raises(AttributeError, match="This ImSwitch has no HistoScanController"):
        api.HistoScanController
    with pytest.raises(AttributeError, match="did you mean setLaserValue"):
        api.LaserController.setLaserValu


def test_search(server):
    found = server.client.api.search("laser")
    names = [fn.__qualname__ for fn in found]
    assert names[:4] == ["LaserController.getLaserActive", "LaserController.getLaserNames",
                         "LaserController.getLaserValue", "LaserController.setLaserValue"]
    assert "LaserController.setLaserValue(laserName=None, value=None)" in repr(found)
    assert repr(server.client.api.search("no-such-thing")) == "no matches"


def test_refresh_reads_the_description_again(server):
    api = server.client.api
    server.spec = dict(server.spec, paths={"/api/version": server.spec["paths"]["/api/version"]})
    api.refresh()
    assert len(api) == 1
    with pytest.raises(AttributeError):
        api.LaserController


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
