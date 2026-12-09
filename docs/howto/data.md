# Files and data

Images saved by the microscope (snaps, recordings, job runs) stay on the microscope, in
its data folder. The client tells you where, and downloads them.

```py
import imswitchclient
client = imswitchclient.connect("192.168.1.42")
```

## A snap

```python
result = client.recordingManager.snapAndWait("cells")
result["relativeFilePath"], result["fullPath"]
```

`relativeFilePath` is relative to the data folder; that is what the download functions
take:

```python
image = client.recordingManager.downloadImage(result["relativeFilePath"])   # numpy, full bit depth
data = client.recordingManager.downloadFile(result["relativeFilePath"])     # the file's bytes
```

```py
client.recordingManager.downloadFile(result["relativeFilePath"], "cells.ome.tiff")   # to disk
```

`downloadImage` reads TIFFs with `tifffile` when it is installed (16-bit and multi-page
TIFFs stay as they are), with Pillow otherwise.

The file is also at `client.recordingManager.dataUrl(relativeFilePath)`, a URL you can
open in the browser.

## Job runs

Each [job](jobs-and-macros.md) run writes to its own folder (OME-Zarr, optionally
OME-TIFF):

```python
runs = client.aufgabenManager.listRuns(limit=5)
```

`client.api.FileManager` lists, previews and downloads files and folders of the data
folder; the web app's file manager shows the same.

## Where the data folder is

On a Raspberry Pi with Docker it is `~/Datasets` (or a USB drive, when one is plugged in
and selected in the web app). Started on a computer, it is the `--data-folder` given to
ImSwitch. `client.api.StorageController` reports and switches it.
