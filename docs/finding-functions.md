# Finding functions

There are three ways in, from the quickest look to everything the server can do.

## 1. `client.summary()`: what is there

```python
client.summary()
```

One overview of the cameras (with exposure and gain), light sources, stage positions,
objective, live view, what is running, and the saved macros. It is also a dict, so you
can use the values:

```python
summary = client.summary()
list(summary["cameras"])          # the camera names
```

## 2. The managers: the common tasks

The client groups the everyday functions by device, with some logic of their own
(waiting for a move or a long exposure, decoding images, switching a pump off when a
cell is interrupted):

| Manager | For |
| --- | --- |
| `client.positionersManager` | [stage](howto/stage.md): move, positions, home, stop |
| `client.settingsManager` | [camera](howto/camera.md) settings: exposure, gain, binning, ROI, temperature |
| `client.recordingManager` | [images](howto/camera.md): snap, save, download, video |
| `client.lasersManager` | [light sources](howto/light.md) on laser / PWM channels |
| `client.ledMatrixManager` | LED matrix patterns |
| `client.aufgabenManager` | [jobs and macros](howto/jobs-and-macros.md) |
| `client.autofocusManager` | [autofocus](howto/autofocus.md) |
| `client.objectiveController` | objective slots |
| `client.liveViewManager` | the server's live stream |
| `client.experimentController` | well-plate / tile experiments of the web app |

Each method has a docstring: `help(client.positionersManager.moveAbsoluteXY)`, or `?` in
Jupyter. The [reference](reference/managers.md) lists them all.

## 3. `client.api`: everything the server offers

ImSwitch describes its own API, and `client.api` is built from that description, so it
has every function of the connected server, matching its version, with the server's
documentation:

```python
client.api
```

```text
ImSwitch API at http://192.168.1.42:80/imswitch/api: 32 controllers, 604 functions
  AufgabenController           22
  AutofocusController          11
  ...
client.api.<Controller> lists its functions; help(client.api.<Controller>.<function>)
explains one; client.api.search('text') finds them.
```

Tab completion works on controllers and functions. Print a controller for its functions:

```python
client.api.LaserController
```

```text
LaserController: 11 functions
  getLaserNames()
      Returns the device names of all lasers. These device names can be passed to ...
  setLaserValue(laserName=None, value=None)
      Sets the value of the specified laser, in the units that the laser uses.
  ...
```

Search when you don't know where a function lives:

```python
client.api.search("exposure")
```

`help()` shows the server's documentation, the parameters with their types and
defaults, and the HTTP call it makes:

```python
help(client.api.SettingsController.setDetectorROI)
```

Call it like any Python function:

```python
client.api.LaserController.getLaserNames()
client.api.PositionerController.movePositioner(axis="X", dist=50, isBlocking=True)
```

Only the arguments you pass are sent; the server fills in its defaults for the rest
(the signature shows them). A wrong argument name fails before anything is sent, with a
suggestion. JSON answers come back as Python lists and dicts, images as numpy arrays.
Give `_timeout=` (seconds) to a call that takes longer than 30 s.

!!! note "Managers or `client.api`?"
    Use a manager where there is one: it adds the waiting and decoding. Use
    `client.api` for everything else, and to see exactly what the server expects.
    Names in `client.api` are the server's (`laserName`, `isBlocking`); the managers use
    Python style (`laser_name`, `is_blocking`).

## In the browser

The same functions are listed, and can be tried, on the server's API page:
`http://<microscope>/imswitch/api/docs`.
