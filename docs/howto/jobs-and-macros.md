# Jobs and macros

A *job* (Aufgabe) is a sequence of steps that ImSwitch runs on the microscope by itself:
a z-stack, a tile scan, a time-lapse, a shutter sequence. You build and save jobs in the
ImSwitch web app (Aufgaben); from Python you list, start, watch and stop them. Because
the microscope runs them, they do not depend on the network or your notebook staying up.

A *macro* is a saved job marked as a macro: it gets a button in Live View and takes a few
parameters, such as the slot of a filter turret.

```py
import imswitchclient
client = imswitchclient.connect("192.168.1.42")
```

```python
aufgaben = client.aufgabenManager
```

## Macros

The macros saved on the microscope, with their parameters:

```py
aufgaben.macros
```

```text
Shutter_turret(position='shut', home_s=2, beta_s=0.7, shut_s=1.4)
```

Each one is an object you call like a function. Its help shows what the parameters mean,
their units and limits:

```py
turret = aufgaben.macros.Shutter_turret
print(turret.help())
turret(position="beta")            # runs it and waits until it has finished
```

Values are checked before anything is sent: `turret(position="closed")` fails with the
allowed choices, and so does a number outside its range. Parameters you leave out keep
the macro's defaults, so retuning a macro in ImSwitch needs no change in your code.

The same by name: `aufgaben.runMacro("Shutter_turret", position="beta")`.

### Make a macro from a template

ImSwitch ships macro templates. Copy one, rename it, save it:

```python
[t["name"] for t in aufgaben.listMacroTemplates()]
```

```python
job = aufgaben.getJob("autofocus_here_macro")
job["name"] = "Autofocus here"
aufgaben.saveJob(job)                     # saved as 'Autofocus_here'
aufgaben.macros
```

```python
aufgaben.macros.Autofocus_here(range_um=10, step_um=5)
```

Saved jobs and macros are JSON files in the `aufgaben` folder of the ImSwitch
configuration (`~/ImSwitchConfig/aufgaben/` on a Raspberry Pi).

### From outside Python

```python
print(aufgaben.curlForMacro("Autofocus_here", range_um=10))
```

```text
curl -sk -X POST http://192.168.1.42:80/imswitch/api/AufgabenController/runAufgabenMacro -H 'Content-Type: application/json' -d '{"name": "Autofocus_here", "parameters": {"range_um": 10.0}, "confirmed": false}'
```

The web app has the same: the copy icon next to a saved job, and "cURL / Python" in a
macro's parameter dialog.

## Jobs

```python
[j["name"] for j in aufgaben.listJobs()]
```

Start a saved job by name, or a job document (a dict), and wait for it:

```py
run = aufgaben.startJob("Overview_zstack")
status = aufgaben.waitForRun(run["run_id"], on_progress=lambda s: print(s["state"], s["frames"]))
```

`waitForRun` returns the final status once the run has finished; it raises
`AufgabenError` when the run was aborted or failed, and `TimeoutError` after `timeout=`
seconds (stopping the run). `startJob(..., wait=True)` does both in one call.

While it runs:

```py
aufgaben.getStatus()          # state, step, frames, elapsed time, a pending question
aufgaben.pause()
aufgaben.resume()
aufgaben.finish()             # stop after the current step, as finished
aufgaben.abort()              # stop now; abort(force=True) also stops the stage and the light
```

A job that asks before a step that could harm something (moving the objective, lighting
the sample) waits with a question; `aufgaben.answerQuestion("yes")` answers it, or start
it with `confirmed=True`.

Where the data went:

```python
aufgaben.listRuns(limit=5)
```

### Building blocks

The steps a job can be built from, and their parameters:

```python
aufgaben.listTasks("illumination")
print(aufgaben.describeTask("set_illumination"))
```

Jobs can also come from [useq-schema](https://pymmcore-plus.github.io/useq-schema/)
sequences (`aufgaben.importUseq(sequence)`) and go back to them (`exportUseq`).

## When the microscope is busy

A job or macro is refused while something else drives the microscope (another job, a
recording, an experiment). The error says what:

```text
AufgabenError: HTTP 409: busy: recording
```
