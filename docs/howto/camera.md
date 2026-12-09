# Camera and images

```py
import imswitchclient
client = imswitchclient.connect("192.168.1.42")
```

```python
camera = client.settingsManager.getDetectorNames()[0]
```

## Settings

```python
client.settingsManager.setDetectorExposureTime(camera, 50)      # ms
client.settingsManager.setDetectorGain(camera, 0)
client.settingsManager.setDetectorBinning(camera, 1)
```

Everything a camera offers, with its current value, type, unit and limits:

```python
status = client.settingsManager.getCameraStatus(camera)
{name: (p.get("value"), p.get("units")) for name, p in status["parameters"].items()}
```

Set any of them by name (the server converts the value to the parameter's type):

```py
client.settingsManager.setDetectorParameterValue("pixel_format", "Mono16", detector_name=camera)
```

Crop the read-out to a region (pixels of the full frame), and back:

```py
client.settingsManager.setDetectorROI(camera, x=100, y=100, w=512, h=512)
client.settingsManager.setDetectorROI(camera, full_frame=True)
```

Cooled cameras:

```py
client.settingsManager.getCameraTemperature(camera)
# {'temperature': -60.03, 'target': -60, 'tecOn': True, 'fanSpeed': 'full', 'overTemperature': None}
client.settingsManager.setCameraTargetTemperature(-60, detector_name=camera)
```

## Take an image

There are two ways, for two purposes.

### Into Python, quickly: `snapNumpyToFastAPI`

```python
image = client.recordingManager.snapNumpyToFastAPI()
image.shape, image.dtype
```

The image comes back over the network as an 8-bit PNG: good for looking, aligning and
quick checks, not for measurements. Nothing is saved on the microscope.

### Saved at full bit depth: `snapAndWait`

```python
result = client.recordingManager.snapAndWait("my_sample")
result["relativeFilePath"]
```

The microscope writes the image (OME-TIFF by default) to its data folder and returns
where. Download it at full bit depth:

```python
full = client.recordingManager.downloadImage(result["relativeFilePath"])
full.dtype            # uint16 for a 16-bit camera
```

`snapAndWait` waits on the server, not on the HTTP request, so it works for exposures of
minutes or hours. Interrupting the cell, or `timeout=` seconds passing, cancels the
exposure on the microscope. The result has a small preview as well:

```python
preview = client.recordingManager.previewToNumpy(result)
```

Formats: `from imswitchclient.recordingManager import SaveFormat`, then
`snapAndWait("name", save_format=SaveFormat.PNG)` (also `TIFF`, `OME_TIFF`, `OME_ZARR`,
`ZARR`, `HDF5`, `JPG`).

## Show it

```py
import matplotlib.pyplot as plt

plt.imshow(full, cmap="gray")
plt.colorbar()
```

## Live frames

While the camera streams to the browser (live view on), the client can receive the same
frames over Socket.IO:

```py
socket = client.socketClient           # connects on first use
frame = socket.latest_frame()          # the newest live view frame (8-bit), or None
```

`socket.set_image_callback(fn)` calls `fn(message)` for every frame.

To read an MJPEG stream instead (only while no other stream runs for that camera):

```py
client.recordingManager.startVideoStream(camera)
frame = client.recordingManager.getVideoFrame()       # BGR, 8-bit
client.recordingManager.stopVideoStream()
```

## Record

```py
from imswitchclient.recordingManager import SaveFormat

client.recordingManager.startRecording(SaveFormat.OME_ZARR, file_name="timelapse")
# ...
client.recordingManager.stopRecording()
```

For time-lapses, stacks and tile scans that should run on their own, use a
[job](jobs-and-macros.md).
