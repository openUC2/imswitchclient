#!/usr/bin/env python
"""MJPEG video: the current endpoint, frames decoded without OpenCV, a stop that returns."""

import io
import os
import sys
import time

import numpy as np
import PIL.Image
import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient.ImSwitchClient as mod  # noqa: E402
import imswitchclient.recordingManager as rec  # noqa: E402
from fake_imswitch import FakeImSwitch, Raw, SPEC, _get  # noqa: E402


def jpeg(value):
    buf = io.BytesIO()
    PIL.Image.fromarray(np.full((8, 10, 3), value, np.uint8)).save(buf, format="JPEG")
    return buf.getvalue()


def mjpeg(*frames):
    return b"".join(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + f + b"\r\n" for f in frames)


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(mod, "socketClient", lambda **kwargs: None)
    paths = dict(SPEC["paths"], **{"/api/LiveViewController/mjpeg_stream": _get("MJPEG.")})
    with FakeImSwitch(spec=dict(SPEC, paths=paths), routes={
        "LiveViewController/mjpeg_stream": Raw(mjpeg(jpeg(10), jpeg(250)),
                                               "multipart/x-mixed-replace;boundary=frame"),
    }) as fake:
        yield fake


def test_frames_from_the_current_endpoint_without_opencv(server, monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", None)          # as if OpenCV were not installed
    client = mod.ImSwitchClient(server.url)
    client.recordingManager.startVideoStream("Andor")
    for _ in range(100):
        frame = client.recordingManager.getVideoFrame()
        if frame is not None and frame.mean() > 200:
            break
        time.sleep(0.02)
    assert frame.shape == (8, 10, 3) and frame.dtype == np.uint8 and frame.mean() > 200
    method, endpoint, params, _ = server.last("LiveViewController/mjpeg_stream")
    assert params == {"startStream": "true", "detectorName": "Andor"}
    t0 = time.time()
    client.recordingManager.stopVideoStream()
    assert time.time() - t0 < 2


def test_no_stream_says_why(server):
    server.routes["LiveViewController/mjpeg_stream"] = {"status": "error",
                                                         "message": "Failed to get MJPEG worker"}
    client = mod.ImSwitchClient(server.url)
    with pytest.raises(RuntimeError, match="socketClient.latest_frame"):
        client.recordingManager.startVideoStream()


def test_smart_names_the_missing_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "cv2", None)
    monkeypatch.delitem(sys.modules, "imswitchclient.smart", raising=False)
    with pytest.raises(ImportError, match=r"imswitchclient\[smart\]"):
        import imswitchclient.smart  # noqa: F401


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
