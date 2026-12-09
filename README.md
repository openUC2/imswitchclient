# imswitchclient

Control an [ImSwitch](https://github.com/openUC2/ImSwitch) microscope from Python: move
the stage, set the camera, switch the light, take images, run jobs and macros. It talks
to ImSwitch's REST API, from a notebook on your laptop, from ImSwitch's own Jupyter, or
from a script on another computer.

[![PyPI Version](https://img.shields.io/pypi/v/imswitchclient.svg)](https://pypi.python.org/pypi/imswitchclient)
[![Tests](https://github.com/openUC2/imswitchclient/actions/workflows/tests.yml/badge.svg)](https://github.com/openUC2/imswitchclient/actions/workflows/tests.yml)

**Documentation: https://openuc2.github.io/imswitchclient/**: connecting, finding
functions, how-to guides (stage, camera, light, jobs and macros, autofocus, data),
troubleshooting and the reference.

## Install

```bash
pip install imswitchclient
```

`pip install "imswitchclient[smart]"` adds OpenCV for `imswitchclient.smart` (closed-loop
microscopy helpers).

## Quick start

```python
import imswitchclient

# the address you open ImSwitch with in the browser; the host or IP is enough
client = imswitchclient.connect("192.168.1.42")

client.summary()                       # cameras, light, stage, objective, what is running
```

```text
ImSwitch v26.1.0 at http://192.168.1.42:80/imswitch/api
  Cameras     Andor: DU888_BV, 1024 x 1024 px, exposure 10 ms, gain 300 EM gain, -60 °C
  Light       LASER0 off, LASER1 off (set to 1023), LASER2 off, LED off
  Stages      ESP32Stage: X 2296.9, Y 79556.4, Z 0.0, A 31300.0 µm
  Objective   20x (slot 1, NA 0.75); slots: 4x, 20x
  Live view   Andor (jpeg)
  Running     nothing
  Macros      Shutter_turret
  Functions   25 controllers, 502 functions: client.api
```

```python
# take an image, move the stage
image = client.recordingManager.snapNumpyToFastAPI()
stage = client.positionersManager.allStageNames[0]
client.positionersManager.movePositioner(stage, "X", 100, is_absolute=False, is_blocking=True)

# a saved image at full bit depth
result = client.recordingManager.snapAndWait("sample")
full = client.recordingManager.downloadImage(result["relativeFilePath"])

# every function of this ImSwitch, with the server's documentation
client.api                                       # controllers
client.api.search("exposure")                    # find functions
help(client.api.SettingsController.setDetectorROI)

# macros saved on the microscope, called like functions
client.aufgabenManager.macros.Shutter_turret(position="beta")
```

Errors say why: a wrong address names where ImSwitch does answer, a refused call carries
the server's reason, a missing controller or function says so.

[examples/getting_started.ipynb](examples/getting_started.ipynb) walks through all of
this; it runs against ImSwitch's simulated microscope, so no hardware is needed.

## Development

```bash
pip install -e ".[test,smart,docs]"
pytest tests                                   # unit tests, no server needed
mkdocs serve                                   # the documentation at http://127.0.0.1:8000
```

`tests/test_docs.py` runs every example of the documentation, and the getting-started
notebook, against a running ImSwitch and checks that each endpoint the managers call
exists there. Point it at a simulated microscope (it moves the stage and saves a macro):

```bash
imswitch --headless --no-ssl --config-file example_virtual_microscope.json
IMSWITCH_TEST_URL=http://localhost:8001 pytest tests/test_docs.py
```

CI does the same with ImSwitch master in Docker (setup in `tests/sim`).

Changes: [CHANGELOG.md](CHANGELOG.md). Contributions are welcome:
[github.com/openUC2/imswitchclient](https://github.com/openUC2/imswitchclient).

## License

MIT
