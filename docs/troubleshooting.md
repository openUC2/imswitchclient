# Troubleshooting

Errors from the client say what the server answered. This page says what to do about
them.

## Connecting

`ImSwitchConnectionError` lists the addresses tried and what each answered; see
[Connecting](connecting.md#when-it-does-not-connect) for each reason. The most common:

- **Port 8001 refused on a Raspberry Pi**: ImSwitch in Docker answers on port 80.
  `imswitchclient.connect("<ip>")` finds it.
- **No answer within 5 s**: the computer is not in the microscope's network or VPN, or
  the microscope is off. Open the address in a browser to check.

## Calls

A call that the server refuses raises `ImSwitchError` (a `requests.HTTPError`) with the
endpoint, the HTTP status and the server's reason:

```text
LaserController/setLaserValue: HTTP 500 Internal Server Error (the server gave no reason; ImSwitch's log has the details)
```

| Status | Meaning | What to do |
| --- | --- | --- |
| 404, "This ImSwitch has no XController" | The controller is not loaded in this microscope's setup, or not in this ImSwitch version. | `client.api` lists what this server has. |
| 404, "X has no function 'y'; did you mean ...?" | A misspelled or renamed function. | Use the suggestion; `client.api.search("...")`. |
| 409, "busy: ..." | Something else drives the microscope (a job, a recording, an experiment). | Wait, or stop it: `client.aufgabenManager.abort()`. |
| 422, "name: Input should be ..." | An argument has the wrong type or is missing. | `help(...)` on the function shows the parameters. |
| 500 | The call failed on the microscope: an unknown device name, hardware not responding. | The ImSwitch log (web app → Logs) has the traceback. |

`e.status`, `e.detail` and `e.endpoint` hold the parts, for code that handles errors:

```py
from imswitchclient import ImSwitchError

try:
    client.lasersManager.setLaserValue("LASER9", 100)
except ImSwitchError as e:
    print(e.status, e.detail)
```

`TypeError` before anything is sent means a wrong argument name for a `client.api`
function; the message suggests the right one.

## Long calls

Calls time out after 30 s of silence from the server. For long waits use the functions
made for them: `snapAndWait` (long exposures), `waitForRun` (jobs),
`autoFocusAndWait`, `moveAbsoluteXY` (long travels); they poll the server instead of
holding one request open. A `client.api` function takes `_timeout=` (seconds).

## Images

- **`snapNumpyToFastAPI` gives 8-bit images**: it sends a PNG for display. For
  measurements use `snapAndWait` and `downloadImage`, which keep the camera's bit depth.
- **`startVideoStream` fails with "sends no MJPEG stream"**: the camera already streams
  to the browser in another format. `client.socketClient.latest_frame()` gives that
  stream's newest frame.
- **`client.socketClient.images` stays empty**: live view is off; frames only arrive
  while the camera streams.

## Still stuck

Open the server's API page in the browser (`http://<microscope>/imswitch/api/docs`) and
try the call there: if it fails there too, it is the server, and the ImSwitch log says
why. Issues: [imswitchclient](https://github.com/openUC2/imswitchclient/issues),
[ImSwitch](https://github.com/openUC2/ImSwitch/issues).
