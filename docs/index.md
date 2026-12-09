# imswitchclient

Control an [ImSwitch](https://github.com/openUC2/ImSwitch) microscope from Python: move
the stage, set the camera, switch the light, take images, run jobs and macros. It talks
to ImSwitch over its REST API, so it works from a Jupyter notebook on your laptop, from
ImSwitch's own Jupyter, or from a script on another computer.

## Install

```bash
pip install imswitchclient
```

`pip install "imswitchclient[smart]"` adds OpenCV, which `imswitchclient.smart` (closed-loop
microscopy helpers) needs.

## Five minutes

Use the address you open ImSwitch with in the browser. A host name or IP is enough:
`connect` finds the port and path.

```py
import imswitchclient

client = imswitchclient.connect("192.168.1.42")
```

See what the microscope has and is doing:

```python
client.summary()
```

```text
ImSwitch v26.1.0 at http://192.168.1.42:80/imswitch/api
  Cameras     WidefieldCamera: VirtualCamera, 400 x 300 px, exposure 20 ms, gain 0
  Light       LED off, LASER off
  Stages      VirtualStage: A 0.0, X 0.0, Y -1000.0, Z 0.0 µm
  Objective   10x (slot 0, NA 0.5); slots: 10x, 20x
  Live view   off
  Running     nothing
  Macros      none
  Functions   32 controllers, 604 functions: client.api
```

Move the stage by 100 µm in X and take an image:

```python
stage = client.positionersManager.allStageNames[0]
client.positionersManager.movePositioner(stage, "X", 100, is_absolute=False, is_blocking=True)

image = client.recordingManager.snapNumpyToFastAPI()     # a numpy array
image.shape
```

## Where next

- [Connecting](connecting.md): addresses, https, ImSwitch's own Jupyter, remote access.
- [Finding functions](finding-functions.md): `client.summary()`, the managers, and
  `client.api`, which has every function of the connected ImSwitch with its documentation.
- How-to guides: [stage](howto/stage.md), [camera and images](howto/camera.md),
  [light sources](howto/light.md), [jobs and macros](howto/jobs-and-macros.md),
  [autofocus](howto/autofocus.md), [files and data](howto/data.md).
- [Troubleshooting](troubleshooting.md): what each error means and what to do.
- [Reference](reference/client.md): every class and function of this library.

!!! tip "No microscope at hand?"
    ImSwitch ships a simulated microscope (`example_virtual_microscope.json`) with a
    virtual camera, stage and lasers. Everything on these pages runs against it; see
    [Connecting](connecting.md#a-simulated-microscope).
