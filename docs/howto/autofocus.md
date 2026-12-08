# Autofocus

ImSwitch's software autofocus moves Z through a range around the current position, takes
an image at each step, and stays at the sharpest one.

```py
import imswitchclient
client = imswitchclient.connect("192.168.1.42")
```

```python
status = client.autofocusManager.autoFocusAndWait(rangez=20, resolutionz=5)
status["state"]
```

`rangez` is the half range in µm (±20 µm here), `resolutionz` the step. The call returns
once the scan has finished, raises `RuntimeError` if the server refuses or the scan fails,
and stops the scan after `timeout=` seconds. Other arguments: `focusAlgorithm` (`"LAPE"`,
the default, and the others the server offers), `tSettle` (s to wait after each Z move),
`twoStage=True` (a coarse then a fine pass).

To start a scan without waiting, use `autoFocus(...)`, then poll `getAutofocusStatus()`
and stop it with `stopAutofocus()`.

## As a macro or a job step

Autofocus is also a step of [jobs](jobs-and-macros.md), e.g. before every tile of a scan,
and the template `autofocus_here_macro` makes it a Live View button.

## Closed loop

`imswitchclient.smart` has building blocks for focus and tracking loops that run in your
notebook: image shifts by phase correlation, stage/camera calibration, a safety box for
closed-loop moves. See the [reference](../reference/smart.md).
