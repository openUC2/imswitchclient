# Examples

Start with **[getting_started.ipynb](getting_started.ipynb)**: connect, see what the
microscope has, find functions, take images, move the stage, list jobs and macros. It is
run against ImSwitch's simulated microscope in CI, so it works with the current client.

The how-to guides of the [documentation](https://openuc2.github.io/imswitchclient/) have
short, tested examples for each task.

## Notebooks for specific experiments

Written for particular setups and ImSwitch versions; read them for ideas and adapt the
addresses and device names. The 0.3 changes to the client do not break them, but they
are not tested automatically, so a server function they call may have changed since.

| Notebook | What it does |
| --- | --- |
| [StageCalibration.ipynb](StageCalibration.ipynb) | Stage-to-camera calibration from image shifts |
| [Notebook_StageCalibration.ipynb](Notebook_StageCalibration.ipynb) | The same, step by step with plots |
| [ImSwitch_Autofocus.ipynb](ImSwitch_Autofocus.ipynb) | Software autofocus on a grid of positions |
| [ImSwitch_FocusMap.ipynb](ImSwitch_FocusMap.ipynb) | A focus map over an area |
| [ImSwitch_Stitching.ipynb](ImSwitch_Stitching.ipynb) | A raster of images, stitched |
| [ImSwitch_DPC.ipynb](ImSwitch_DPC.ipynb) | Differential phase contrast with an LED matrix |
| [SensorDarkCalibration.ipynb](SensorDarkCalibration.ipynb) | Dark-frame and read-noise calibration of a camera |
| [EMBOCourseMicroscopePipetting.ipynb](EMBOCourseMicroscopePipetting.ipynb) | Course exercise: positions for pipetting |

## Scripts

`capture_image.py`, `dpc_standalone.py`, `mda_demo.py` and `mda_examples.py` (useq-schema
sequences), and the `test*.py` scripts used while developing the client.

With 0.3, `imswitchclient.connect("<address>")` is the easier way to connect than the
`imc.ImSwitchClient(...)` most of these use; both work.
