#!/usr/bin/env python
"""Request-level tests for the managers of `ImSwitchClient`.

No server needed: `get_json` / `post_json` are replaced by a recorder that
stores every call and answers from a canned table, so each test checks which
endpoint a wrapper hits and with which parameters. Runs with pytest or
standalone: `python tests/test_imswitchclient.py`.
"""

import base64
import io
import os
import sys
import threading
import unittest

import numpy as np
import PIL.Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient.ImSwitchClient as mod  # noqa: E402
from imswitchclient.recordingManager import SaveFormat  # noqa: E402

BASE = "http://pi:80/imswitch/api"


class Recorder:
    """Stands in for the HTTP layer. `answers` maps an endpoint suffix
    (e.g. 'RecordingController/getSnapStatus') to a value or a callable."""

    def __init__(self):
        self.calls = []
        self.answers = {}
        self.timeouts = {}          # endpoint -> timeout of its last request

    def _answer(self, method, path, params, body):
        endpoint = path.replace(BASE + "/", "")
        self.calls.append((method, endpoint, dict(params or {}), body))
        answer = self.answers.get(endpoint)
        return answer(params) if callable(answer) else answer

    def get_json(self, path, payload={}, headers={}, timeout=30):
        self.timeouts[path.replace(BASE + "/", "")] = timeout
        return self._answer("GET", path, payload, None)

    def post_json(self, path, payload={}, headers={}, wait_on_task="auto",
                  params=None, timeout=30):
        return self._answer("POST", path, params, payload)

    def endpoints(self):
        return [c[1] for c in self.calls]

    def last(self, endpoint):
        return next(c for c in reversed(self.calls) if c[1] == endpoint)


_ORIGINAL = {"get_json": mod.ImSwitchClient.get_json,
             "post_json": mod.ImSwitchClient.post_json,
             "socketClient": mod.socketClient}


def tearDownModule():
    """Give the other test modules the real HTTP layer back."""
    mod.ImSwitchClient.get_json = _ORIGINAL["get_json"]
    mod.ImSwitchClient.post_json = _ORIGINAL["post_json"]
    mod.socketClient = _ORIGINAL["socketClient"]


def make_client():
    rec = Recorder()
    rec.answers["PositionerController/getPositionerNames"] = ["ESP32Stage"]
    mod.ImSwitchClient.get_json = lambda self, *a, **k: rec.get_json(*a, **k)
    mod.ImSwitchClient.post_json = lambda self, *a, **k: rec.post_json(*a, **k)
    mod.socketClient = lambda **kwargs: None
    client = mod.ImSwitchClient("http://pi/imswitch/api")
    rec.calls.clear()
    return client, rec


class TestPositioners(unittest.TestCase):
    def test_stop_uses_stopAxis(self):
        client, rec = make_client()
        client.positionersManager.stop(None, "X")
        self.assertEqual(rec.last("PositionerController/stopAxis")[2],
                         {"positionerName": "ESP32Stage", "axis": "X"})

    def test_move_forever_defaults_to_first_stage(self):
        client, rec = make_client()
        client.positionersManager.movePositionerForever(axis="Y", speed=200, is_stop=False)
        self.assertEqual(rec.last("PositionerController/movePositionerForever")[2],
                         {"positionerName": "ESP32Stage", "axis": "Y", "speed": 200,
                          "is_stop": False})

    def test_stop_all_axes(self):
        client, rec = make_client()
        client.positionersManager.stopAllAxes()
        self.assertIn("PositionerController/stopAllAxes", rec.endpoints())


class TestMoveTimeouts(unittest.TestCase):
    MOVE = "PositionerController/movePositioner"
    POS = "PositionerController/getPositionerPositions"

    def test_blocking_moves_get_a_long_timeout(self):
        client, rec = make_client()
        client.positionersManager.movePositioner(None, "Y", 0, is_blocking=True)
        self.assertEqual(rec.timeouts[self.MOVE], 300)
        client.positionersManager.movePositioner(None, "Y", 0, is_blocking=False)
        self.assertEqual(rec.timeouts[self.MOVE], 30)

    def test_move_absolute_xy_scales_timeout_with_travel(self):
        # the failure seen in the field: 165 mm of Y travel at 5000 µm/s
        client, rec = make_client()
        readings = iter([{"X": 47384.7, "Y": 164588.1}, {"X": 0.0, "Y": 120000.0},
                         {"X": 0.0, "Y": 2.0}])
        rec.answers[self.POS] = lambda p: {"ESP32Stage": next(readings)}
        pos = client.positionersManager.moveAbsoluteXY(0, 0, speed=5000, poll=0)
        self.assertEqual(pos["Y"], 2.0)
        self.assertGreater(rec.timeouts[self.MOVE], 2 * 164588 / 5000)
        moves = [c[2] for c in rec.calls if c[1] == self.MOVE]
        self.assertEqual([(m["axis"], m["dist"], m["isAbsolute"]) for m in moves],
                         [("X", 0, True), ("Y", 0, True)])

    def test_move_absolute_xy_survives_a_request_timeout(self):
        import requests
        client, rec = make_client()
        readings = iter([{"X": 0.0, "Y": 0.0}, {"X": 500.0, "Y": 0.0}, {"X": 1000.0, "Y": 0.0}])
        rec.answers[self.POS] = lambda p: {"ESP32Stage": next(readings)}

        def slow(_params):
            raise requests.exceptions.ReadTimeout("still moving")

        rec.answers[self.MOVE] = slow
        pos = client.positionersManager.moveAbsoluteXY(1000, 0, poll=0)
        self.assertEqual(pos["X"], 1000.0)

    def test_move_absolute_xy_reports_a_stage_that_never_arrives(self):
        client, rec = make_client()
        rec.answers[self.POS] = {"ESP32Stage": {"X": 0.0, "Y": 0.0}}
        with self.assertRaisesRegex(TimeoutError, "X=0.0 Y=0.0"):
            client.positionersManager.moveAbsoluteXY(1000, 0, timeout=0.05, poll=0.01)


class TestLasers(unittest.TestCase):
    def test_run_laser_for_switches_off(self):
        client, rec = make_client()
        client.lasersManager.runLaserFor("LASER1", 1023, 0.05, tick=0.01)
        values = [c[2] for c in rec.calls if c[1].startswith("LaserController/set")]
        self.assertEqual(values[0], {"laserName": "LASER1", "value": 1023})
        self.assertEqual(values[-2:], [{"laserName": "LASER1", "value": 0},
                                       {"laserName": "LASER1", "active": False}])

    def test_run_laser_for_switches_off_on_error(self):
        client, rec = make_client()

        def boom(_elapsed):
            raise RuntimeError("tick failed")

        with self.assertRaises(RuntimeError):
            client.lasersManager.runLaserFor("LASER2", 500, 10, on_tick=boom)
        self.assertEqual(rec.last("LaserController/setLaserActive")[2],
                         {"laserName": "LASER2", "active": False})

    def test_run_laser_for_honours_stop_event(self):
        client, rec = make_client()
        stop = threading.Event()
        stop.set()
        client.lasersManager.runLaserFor("LASER1", 1023, 60, stop_event=stop)  # returns at once
        self.assertEqual(rec.last("LaserController/setLaserValue")[2]["value"], 0)


class TestSettings(unittest.TestCase):
    def test_camera_temperature_from_hardware_parameters(self):
        client, rec = make_client()
        rec.answers["SettingsController/getCameraStatus"] = {
            "hardwareParameters": {"temperature_c": -29.6, "tec_target_c": -30.0, "tec_on": True}}
        t = client.settingsManager.getCameraTemperature("Toupcam")
        self.assertEqual((t["temperature"], t["target"], t["tecOn"]), (-29.6, -30.0, True))
        self.assertIsNone(t["fanSpeed"])

    def test_target_temperature_is_a_typed_post(self):
        client, rec = make_client()
        client.settingsManager.setCameraTargetTemperature(-30, detector_name="Toupcam")
        method, _, _, body = rec.last("SettingsController/setDetectorParameterValue")
        self.assertEqual((method, body),
                         ("POST", {"detectorName": "Toupcam", "name": "target_temperature",
                                   "value": -30}))

    def test_camera_temperature_from_andor_parameters(self):
        client, rec = make_client()
        rec.answers["SettingsController/getCameraStatus"] = {"parameters": {
            "temperature": {"value": -60.03}, "target_temperature": {"value": -60},
            "cooler": {"value": True}, "fan_mode": {"value": "full"}}}
        t = client.settingsManager.getCameraTemperature("Andor")
        self.assertEqual((t["temperature"], t["target"], t["tecOn"], t["fanSpeed"]),
                         (-60.03, -60, True, "full"))

    def test_roi_as_the_server_expects_it(self):
        client, rec = make_client()
        client.settingsManager.setDetectorROI("Cam", 100, 40, 200, 120)
        self.assertEqual(rec.last("SettingsController/setDetectorROI")[2],
                         {"detectorName": "Cam", "frameStart": [100, 40], "shape": [200, 120]})
        client.settingsManager.setDetectorROI("Cam", full_frame=True)
        self.assertEqual(rec.last("SettingsController/setDetectorROI")[2],
                         {"detectorName": "Cam", "fullFrame": "true"})
        # servers before frameStart/shape took x, y, w, h
        client._openapi = {"paths": {"/api/SettingsController/setDetectorROI": {"get": {
            "parameters": [{"name": n} for n in ("detectorName", "x", "y", "w", "h")]}}}}
        client.settingsManager.setDetectorROI("Cam", 1, 2, 3, 4)
        self.assertEqual(rec.last("SettingsController/setDetectorROI")[2],
                         {"detectorName": "Cam", "x": 1, "y": 2, "w": 3, "h": 4})

    def test_detector_mode(self):
        client, rec = make_client()
        client.settingsManager.setDetectorMode("Toupcam", is_auto=False)
        self.assertEqual(rec.last("SettingsController/setDetectorMode")[2],
                         {"detectorName": "Toupcam", "isAuto": False})


class TestRecording(unittest.TestCase):
    def _png_data_url(self):
        buf = io.BytesIO()
        PIL.Image.fromarray(np.arange(12, dtype=np.uint8).reshape(3, 4)).save(buf, format="PNG")
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    def test_snap_and_wait_polls_until_done(self):
        client, rec = make_client()
        rec.answers["RecordingController/startSnap"] = {"jobId": "j1", "status": "pending"}
        states = iter(["running", "running", "done"])
        rec.answers["RecordingController/getSnapStatus"] = lambda p: {
            "status": next(states), "result": {"relativeFilePath": "/recordings/a.tif"}}
        seen = []
        result = client.recordingManager.snapAndWait("dark", SaveFormat.OME_TIFF, poll=0,
                                                     on_progress=seen.append)
        self.assertEqual(result["relativeFilePath"], "/recordings/a.tif")
        self.assertEqual(len(seen), 3)
        self.assertEqual(rec.last("RecordingController/startSnap")[2]["saveFormat"], 7)
        self.assertEqual(rec.last("RecordingController/getSnapStatus")[2], {"jobId": "j1"})

    def test_snap_and_wait_cancels_on_stop(self):
        client, rec = make_client()
        rec.answers["RecordingController/startSnap"] = {"jobId": "j2"}
        rec.answers["RecordingController/getSnapStatus"] = {"status": "running"}
        stop = threading.Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            client.recordingManager.snapAndWait(poll=0.01, stop_event=stop)
        self.assertEqual(rec.last("RecordingController/cancelSnap")[2], {"jobId": "j2"})

    def test_snap_and_wait_raises_on_server_error(self):
        client, rec = make_client()
        rec.answers["RecordingController/startSnap"] = {"jobId": "j3"}
        rec.answers["RecordingController/getSnapStatus"] = {"status": "error", "error": "no camera"}
        with self.assertRaisesRegex(RuntimeError, "no camera"):
            client.recordingManager.snapAndWait(poll=0)

    def test_preview_to_numpy(self):
        image = mod.recordingManager.previewToNumpy({"previewImage": self._png_data_url()})
        self.assertEqual(image.shape, (3, 4))
        self.assertEqual(int(image[2, 3]), 11)
        self.assertIsNone(mod.recordingManager.previewToNumpy({}))

    def test_start_recording_sends_the_servers_argument_names(self):
        client, rec = make_client()
        client.recordingManager.startRecording(SaveFormat.OME_ZARR, file_name="run1")
        self.assertEqual(rec.last("RecordingController/startRecording")[2],
                         {"mSaveFormat": SaveFormat.OME_ZARR.value, "fileName": "run1"})

    def test_data_url(self):
        client, _ = make_client()
        self.assertEqual(client.recordingManager.dataUrl("/recordings/2026/a.tif"),
                         "http://pi:80/imswitch/data/recordings/2026/a.tif")


class TestUC2Config(unittest.TestCase):
    def test_bus_power_error_raises(self):
        client, rec = make_client()
        rec.answers["UC2ConfigController/setBusPower"] = {"status": "error", "message": "no ESP32"}
        with self.assertRaisesRegex(RuntimeError, "no ESP32"):
            client.uc2ConfigManager.setBusPower(False)
        self.assertEqual(rec.last("UC2ConfigController/setBusPower")[2], {"enable": False})

    def test_bus_power_and_wait_stops_early(self):
        client, rec = make_client()
        rec.answers["UC2ConfigController/setBusPower"] = {"status": "success", "power": 1}
        stop = threading.Event()
        stop.set()
        response = client.uc2ConfigManager.setBusPowerAndWait(True, settle=60, stop_event=stop)
        self.assertEqual(response["power"], 1)


class TestLiveView(unittest.TestCase):
    def test_start_live_view_query_and_body(self):
        client, rec = make_client()
        client.liveViewManager.startLiveView("Toupcam", params={"jpeg_quality": 50})
        method, _, query, body = rec.last("LiveViewController/startLiveView")
        self.assertEqual(method, "POST")
        self.assertEqual(query, {"protocol": "jpeg", "force": False, "detectorName": "Toupcam"})
        self.assertEqual(body, {"jpeg_quality": 50})


TURRET = {
    "name": "Shutter_turret", "title": "Shutter turret", "description": "3-slot turret",
    "parameters": {
        "position": {"type": "choice", "default": "shut", "choices": ["open", "beta", "shut"],
                     "title": "Slot"},
        "home_s": {"type": "number", "default": 2, "minimum": 0.1, "maximum": 10.0, "unit": "s"},
        "drive": {"type": "number", "default": 1023, "minimum": 0.0, "ui": "hidden"},
    },
}


class TestAufgaben(unittest.TestCase):
    RUN = "AufgabenController/runAufgabenMacro"
    STATUS = "AufgabenController/getAufgabenStatus"

    def client(self, states=("running", "finished")):
        client, rec = make_client()
        rec.answers["AufgabenController/listAufgabenMacros"] = [TURRET]
        rec.answers[self.RUN] = {"run_id": "r1", "folder": None}
        states = iter(states)
        rec.answers[self.STATUS] = lambda p: {"run_id": "r1", "job": "Shutter turret",
                                              "state": next(states), "message": "pin error"}
        return client, rec

    def test_macro_object_runs_with_defaults_and_waits(self):
        client, rec = self.client()
        macros = client.aufgabenManager.macros
        self.assertIn("Shutter_turret", dir(macros))
        status = macros.Shutter_turret(position="beta", poll=0)
        self.assertEqual(status["state"], "finished")
        method, _, _, body = rec.last(self.RUN)
        self.assertEqual(method, "POST")
        self.assertEqual(body, {"name": "Shutter_turret", "parameters": {"position": "beta"},
                                "confirmed": False})
        self.assertEqual(rec.endpoints().count(self.STATUS), 2)

    def test_bad_values_fail_before_anything_is_sent(self):
        client, rec = self.client()
        for bad in ({"position": "closed"}, {"home_s": 60}, {"slot": "shut"}):
            with self.assertRaises(ValueError):
                client.aufgabenManager.runMacro("Shutter_turret", **bad)
        self.assertNotIn(self.RUN, rec.endpoints())
        with self.assertRaises(KeyError):
            client.aufgabenManager.getMacro("Shutter")

    def test_failed_run_raises_with_the_server_message(self):
        from imswitchclient.aufgabenManager import AufgabenError
        client, _ = self.client(states=("running", "failed"))
        with self.assertRaises(AufgabenError) as ctx:
            client.aufgabenManager.runMacro("Shutter_turret", poll=0)
        self.assertIn("pin error", str(ctx.exception))

    def test_no_wait_returns_the_run_id(self):
        client, rec = self.client()
        started = client.aufgabenManager.runMacro("Shutter_turret", wait=False)
        self.assertEqual(started["run_id"], "r1")
        self.assertNotIn(self.STATUS, rec.endpoints())

    def test_help_and_curl(self):
        client, _ = self.client()
        macro = client.aufgabenManager.getMacro("Shutter_turret")
        self.assertEqual(macro.signature(), "Shutter_turret(position='shut', home_s=2)")
        self.assertIn("one of ['open', 'beta', 'shut']", macro.help())
        self.assertIn("[advanced]", macro.help())
        curl = macro.curl(position="open")
        self.assertIn("http://pi:80/imswitch/api/AufgabenController/runAufgabenMacro", curl)
        self.assertIn('"parameters": {"position": "open"}', curl)   # timing stays the macro's

    def test_describe_task(self):
        client, rec = make_client()
        rec.answers["AufgabenController/getAufgabenCatalog"] = [{
            "id": "set_illumination", "kind": "task", "category": "Illumination",
            "title": "Set illumination", "available": True,
            "flags": {"emits_light": True, "moves_z": False},
            "schema": {"required": ["source"], "properties": {
                "source": {"type": "string", "enum": ["LASER1", "LED"]},
                "intensity": {"anyOf": [{"type": "number"}, {"type": "null"}], "default": None},
            }}}]
        self.assertEqual(client.aufgabenManager.listTasks("illumination")[0]["parameters"],
                         ["source", "intensity"])
        text = client.aufgabenManager.describeTask("set_illumination")
        self.assertIn("source: string, required  one of ['LASER1', 'LED']", text)
        self.assertIn("intensity: number = None", text)
        self.assertIn("emits_light", text)


if __name__ == "__main__":
    unittest.main()
