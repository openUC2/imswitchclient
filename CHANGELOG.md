# Changelog

## 0.3.0

Easier to connect, every server function at hand, errors that say why.

### New

- `imswitchclient.connect(url)`: give the address you use in the browser, or just the host;
  it finds the port and path (80 on a Raspberry Pi, 8001 for ImSwitch on a computer,
  http or https).
- `client.summary()`: cameras with exposure and gain, light sources, stage positions,
  objective, live view, running jobs and macros, in one overview.
- `client.api`: every function of the connected ImSwitch, built from the API description
  it serves, with the server's documentation in `help()`, tab completion and
  `client.api.search("text")`.
- `client.aufgabenManager`: run macros like functions (`aufgaben.macros.Shutter_turret(position="beta")`),
  start and watch jobs, browse the building blocks.
- `client.socketClient` reads the live view frames current servers send;
  `latest_frame()` gives the newest as a numpy array.
- `with imswitchclient.connect(...) as client:` and `client.close()`.
- Documentation site with how-to guides and a reference.

### Changed

- Errors: `ImSwitchError` carries the server's reason and says when a controller or
  function is missing; `ImSwitchConnectionError` says why an address does not answer
  and where ImSwitch does. Both subclass the `requests` exceptions raised before.
- One HTTP session for all calls; a connection attempt gives up after 5 s instead of 30.
- Socket.IO connects on first use of `client.socketClient` instead of when connecting,
  and keeps the last 100 messages instead of all of them.
- The positioner names are read on first use, so a server without a stage can be
  connected to.
- OpenCV is optional (`pip install "imswitchclient[smart]"`): only `imswitchclient.smart`
  needs it. matplotlib is no longer installed (nothing imported it). `msgpack` is new.
- `from imswitchclient import ImSwitchClient` followed by `ImSwitchClient(url)` works.

### Fixed

- `settingsManager.setDetectorROI` sent arguments current servers ignore, which reset
  the camera to its full frame; it now crops as asked (`full_frame=True` restores).
- `settingsManager.getCameraTemperature` returned None for every field on Andor cameras.
- `recordingManager.startRecording` ignored the save format; it also takes `file_name`.
- `recordingManager.startVideoStream` used an endpoint ImSwitch removed, and
  `stopVideoStream` never returned.
- `histoscanManager` and `communicationManager.getImage` call endpoints ImSwitch no
  longer has; their documentation says so.
