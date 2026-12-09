#!/usr/bin/env python
"""`client.summary()`: one overview, a part that fails says why."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient.ImSwitchClient as mod  # noqa: E402
from fake_imswitch import FakeImSwitch, SPEC, _get  # noqa: E402

PATHS = dict(SPEC["paths"])
PATHS["/api/SettingsController/getCameraStatus"] = _get("Status of a camera.")
PATHS["/api/ObjectiveController/getstatus"] = _get("Objective status.")
PATHS["/api/LiveViewController/getActiveStreams"] = _get("Active streams.")
PATHS["/api/RecordingController/getRecordingStatus"] = _get("Recording status.")

ROUTES = {
    "version": {"version": "v2.1"},
    "SettingsController/getDetectorNames": ["Andor", "Overview"],
    "SettingsController/getCameraStatus": lambda p, b: {
        "Andor": {"model": "DU888_BV", "isMock": False, "isConnected": True,
                  "currentWidth": 1024, "currentHeight": 1024, "binning": 1,
                  "parameters": {"exposure": {"value": 10.0, "units": "ms"},
                                 "gain": {"value": 300, "units": "EM gain"},
                                 "temperature": {"value": -60.0, "units": "°C"}}},
        "Overview": (500, {"detail": "camera unplugged"}),
    }[p["detectorName"]],
    "LaserController/getLaserNames": ["LASER1", "LED"],
    "LaserController/getLaserValue": lambda p, b: {"LASER1": 1023, "LED": 0}[p["laserName"]],
    "LaserController/getLaserActive": lambda p, b: p["laserName"] == "LASER1",
    "PositionerController/getPositionerNames": ["Stage"],
    "PositionerController/getPositionerPositions": {"Stage": {"X": 1.0, "Y": 2.25, "Z": 0.0}},
    "ObjectiveController/getstatus": {"currentObjective": 1, "objectiveName": "20x", "NA": 0.75,
                                      "availableObjectivesNames": ["4x", "20x"]},
    "LiveViewController/getActiveStreams": {"active_streams": [{"detector": "Andor",
                                                                "protocol": "jpeg"}]},
    "AufgabenController/getAufgabenStatus": {"job": "Z stack", "state": "running"},
    "AufgabenController/listAufgabenMacros": [{"name": "Shutter_turret"}],
    "RecordingController/getRecordingStatus": {"is_recording": False},
}


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mod, "socketClient", lambda **kwargs: None)
    with FakeImSwitch(routes=ROUTES, spec=dict(SPEC, paths=PATHS)) as fake:
        yield fake


def test_summary_text(server):
    summary = mod.ImSwitchClient(server.url).summary()
    text = repr(summary)
    assert text.startswith(f"ImSwitch v2.1 at {server.url}")
    assert "Cameras     ? (SettingsController/getCameraStatus: HTTP 500" in text  # Overview fails
    assert "Light       LASER1 on (1023), LED off" in text
    assert "Stages      Stage: X 1.0, Y 2.2, Z 0.0 µm" in text
    assert "Objective   20x (slot 1, NA 0.75); slots: 4x, 20x" in text
    assert "Live view   Andor (jpeg)" in text
    assert "Running     job 'Z stack' running" in text
    assert "Macros      Shutter_turret" in text
    assert "Functions" in text
    assert summary["stages"]["Stage"]["Y"] == 2.25          # also a dict


def test_cameras_and_missing_controllers(server):
    server.routes["SettingsController/getDetectorNames"] = ["Andor"]
    paths = {k: v for k, v in PATHS.items() if "ObjectiveController" not in k}
    server.spec = dict(SPEC, paths=paths)
    summary = mod.ImSwitchClient(server.url).summary()
    assert "objective" not in summary                         # not asked: not on this server
    assert "Andor: DU888_BV, 1024 x 1024 px, exposure 10 ms, gain 300 EM gain, -60 °C" \
        in repr(summary)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
