# Stage

All positions and distances are in µm, in ImSwitch's user frame (the coordinates the web
app shows).

```py
import imswitchclient
client = imswitchclient.connect("192.168.1.42")
stages = client.positionersManager
```

```python
stages = client.positionersManager
```

## Where is it?

```python
stages.getPositionerPositions()
```

```text
{'VirtualStage': {'A': 0.0, 'X': 100.0, 'Y': -1000.0, 'Z': 0.0}}
```

`stages.allStageNames` lists the positioners; calls that take a `positioner_name` use the
first when you pass `None`.

## Move

```python
stage = stages.allStageNames[0]
stages.movePositioner(stage, "X", 250, is_absolute=False, is_blocking=True)   # 250 µm further
stages.movePositioner(stage, "Z", 0, is_absolute=True, is_blocking=True)      # to Z = 0
```

!!! warning "`movePositioner` moves to a position by default"
    `is_absolute` defaults to `True`: `movePositioner(stage, "X", 250)` goes **to**
    X = 250 µm. Pass `is_absolute=False` for a step.

`is_blocking=True` returns once the move is done; `False` returns at once while the stage
travels. `speed` is in µm/s.

### X and Y together

`moveAbsoluteXY` returns once the stage *reports* the target (within `tolerance_um`), so
the next image is taken where you asked, even after a long travel:

```python
stages.moveAbsoluteXY(1000, -500)
stages.moveRelativeXY(100, 0)
```

## A small raster

```python
x0, y0 = stages.getPositionerPositions()[stage]["X"], stages.getPositionerPositions()[stage]["Y"]
images = []
for dy in (0, 200):
    for dx in (0, 200, 400):
        stages.moveAbsoluteXY(x0 + dx, y0 + dy)
        images.append(client.recordingManager.snapNumpyToFastAPI())
stages.moveAbsoluteXY(x0, y0)
len(images)
```

For real tile scans with stitching, focus maps and OME-Zarr output, use a
[job](jobs-and-macros.md) instead: it runs on the microscope, so it does not depend on
the network, and it keeps running if your notebook stops.

## Home and stop

```py
stages.homeAxis(stage, "X", is_blocking=True)     # drive to the end switch
stages.stopAllAxes(stage)                         # stop every axis now
stages.stop(stage, "Z")                           # stop one axis
```

## Everything else

`client.api.PositionerController` has the remaining functions of the stage (speeds,
encoders, stage offsets, joystick-style continuous moves). Print it for the list.
