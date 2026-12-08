"""`client.summary()`: what the connected microscope has, and what it is doing.

One call to see the cameras with their exposure and gain, the light sources, the
stage positions, the objective, live view, running jobs and the macros. Only the
controllers the server has are asked; a part that cannot be read says why
instead of failing the whole summary.
"""

from .api import endpoints_by_controller


class Summary(dict):
    """What `client.summary()` found: a dict, printed as a short overview."""

    def __repr__(self):
        return self.text()

    def _repr_pretty_(self, p, cycle):      # IPython / Jupyter
        p.text(self.text())

    def text(self):
        version = self.get("version")
        lines = [f"ImSwitch {version + ' ' if isinstance(version, str) else ''}at {self['url']}"]
        for label, key, render in _SECTIONS:
            if key not in self:
                continue
            value = self[key]
            if isinstance(value, dict) and "error" in value:
                rows = [f"? ({value['error']})"]
            else:
                rows = render(value) or ["none"]
            lines.append(f"  {label:<11} {rows[0]}")
            lines += [f"  {'':<11} {row}" for row in rows[1:]]
        return "\n".join(lines)


def _num(value):
    return f"{value:g}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)


def _with_unit(entry):
    value, unit = entry
    return f"{_num(value)} {unit}" if unit and unit != "arb.u." else _num(value)


def _cameras(cameras):
    rows = []
    for name, c in cameras.items():
        parts = [c.get("model") or "?"]
        if c.get("mock"):
            parts[0] = "simulated" if c.get("connected") is not False else "mock (not connected)"
        if c.get("size"):
            parts.append(f"{c['size'][0]} x {c['size'][1]} px")
        for key in ("exposure", "gain"):
            if c.get(key):
                parts.append(f"{key} {_with_unit(c[key])}")
        if c.get("temperature"):
            parts.append(_with_unit(c["temperature"]))
        rows.append(f"{name}: " + ", ".join(parts))
    return rows


def _light(lasers):
    out = []
    for name, l in lasers.items():
        if l.get("active"):
            out.append(f"{name} on ({_num(l.get('value'))})")
        else:
            out.append(f"{name} off" + (f" (set to {_num(l['value'])})" if l.get("value") else ""))
    return [", ".join(out)] if out else []


def _stages(stages):
    return [f"{name}: " + ", ".join(f"{axis} {value:.1f}" for axis, value in axes.items()) + " µm"
            for name, axes in stages.items()]


def _objective(o):
    text = f"{o.get('name')} (slot {o.get('slot')}"
    text += f", NA {_num(o['NA'])})" if o.get("NA") else ")"
    if o.get("available"):
        text += "; slots: " + ", ".join(str(n) for n in o["available"])
    return [text]


def _running(r):
    busy = []
    if r.get("job_state") in ("running", "paused"):
        busy.append(f"job {r.get('job')!r} {r['job_state']}")
    if r.get("experiment") not in (None, "idle"):
        busy.append(f"experiment {r['experiment']}")
    if r.get("recording"):
        busy.append("recording")
    text = ", ".join(busy) or "nothing"
    if not busy and r.get("job"):
        text += f" (last job: {r['job']}, {r.get('job_state')})"
    return [text]


_SECTIONS = [
    ("Cameras", "cameras", _cameras),
    ("Light", "lasers", _light),
    ("Stages", "stages", _stages),
    ("Objective", "objective", _objective),
    ("Live view", "live", lambda s: [", ".join(f"{x['detector']} ({x['protocol']})" for x in s)]
     if s else ["off"]),
    ("Running", "running", _running),
    ("Macros", "macros", lambda m: [", ".join(m)] if m else []),
    ("Functions", "functions", lambda f: [f"{f['controllers']} controllers, {f['functions']} "
                                          f"functions: client.api"]),
]


def _reason(error):
    text = str(error).split("\n", 1)[0]
    return text if len(text) <= 120 else text[:117] + "..."


def summarize(client):
    """A `Summary` of the microscope behind `client`."""
    index = endpoints_by_controller(getattr(client, "_openapi", None))

    def has(controller):
        return not index or controller in index

    def get(path, **params):
        return client.get_json(f"/{path}", payload=params, timeout=10)

    out = Summary(url=client.base_uri)

    def section(key, controller, read):
        if controller and not has(controller):
            return
        try:
            out[key] = read()
        except Exception as e:      # one part failing must not hide the others
            out[key] = {"error": _reason(e)}

    def version():
        return get("version").get("version")

    def cameras():
        found = {}
        for name in get("SettingsController/getDetectorNames"):
            status = get("SettingsController/getCameraStatus", detectorName=name)
            params = status.get("parameters") or {}

            def value(key):
                p = params.get(key)
                return (p.get("value"), p.get("units")) if isinstance(p, dict) else None
            found[name] = {
                "model": status.get("model"), "mock": status.get("isMock"),
                "connected": status.get("isConnected"),
                "size": ([status["currentWidth"], status["currentHeight"]]
                         if "currentWidth" in status else None),
                "binning": status.get("binning"),
                "exposure": value("exposure"), "gain": value("gain"),
                "temperature": value("temperature")}
        return found

    def lasers():
        return {name: {"value": get("LaserController/getLaserValue", laserName=name),
                       "active": get("LaserController/getLaserActive", laserName=name)}
                for name in get("LaserController/getLaserNames")}

    def objective():
        s = get("ObjectiveController/getstatus")
        return {"slot": s.get("currentObjective"), "name": s.get("objectiveName"),
                "NA": s.get("NA"), "available": s.get("availableObjectivesNames")}

    def live():
        return get("LiveViewController/getActiveStreams").get("active_streams", [])

    def running():
        r = {}
        if has("AufgabenController"):
            status = get("AufgabenController/getAufgabenStatus")
            r.update(job=status.get("job"), job_state=status.get("state"))
        if has("ExperimentController"):
            r["experiment"] = get("ExperimentController/getExperimentStatus").get("status")
        if has("RecordingController"):
            r["recording"] = get("RecordingController/getRecordingStatus").get("is_recording")
        return r

    section("version", None, version)
    section("cameras", "SettingsController", cameras)
    section("lasers", "LaserController", lasers)
    section("stages", "PositionerController",
            lambda: get("PositionerController/getPositionerPositions"))
    section("objective", "ObjectiveController", objective)
    section("live", "LiveViewController", live)
    section("running", None, running)
    section("macros", "AufgabenController",
            lambda: [m["name"] for m in get("AufgabenController/listAufgabenMacros")])
    if index:
        api = client.api
        out["functions"] = {"controllers": len(api.controllers), "functions": len(api)}
    return out
