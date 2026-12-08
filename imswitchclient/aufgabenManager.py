"""Aufgaben: composable acquisition jobs and macros (AufgabenController).

A macro is a job saved on the microscope with ``metadata.macro``; the Live View
shows it as a button. Here every macro is an object you can inspect and call::

    aufgaben = client.aufgabenManager
    aufgaben.macros                                  # table: name, parameters, defaults
    aufgaben.macros.Shutter_turret                   # its parameters, units, choices
    aufgaben.macros.Shutter_turret(position="shut")  # run it and wait until it ended
    aufgaben.runMacro("Shutter_turret", position="beta")   # the same by name

    aufgaben.listTasks()                             # the steps a job can be built from
    print(aufgaben.describeTask("set_illumination"))

Values are checked against the macro's parameters before anything is sent, so a
typo fails here and not halfway through a run. Refusals of the server (another
job running, ask-first steps not confirmed) raise `AufgabenError` with the
server's reason.
"""
import json
import shlex
import time
from collections.abc import Mapping

import requests

from .errors import ImSwitchError, server_detail

ACTIVE_STATES = ("running", "paused")


class AufgabenError(ImSwitchError, RuntimeError):
    """The server refused a job or macro, or the run did not finish.

    An `ImSwitchError` (so `status`, `detail` and `endpoint` are set for a refusal) and,
    as before, a `RuntimeError`.
    """


# --------------------------------------------------------------------------- #
# parameters                                                                   #
# --------------------------------------------------------------------------- #
def _bool(value):
    if isinstance(value, str):
        if value.strip().lower() in ("1", "true", "yes", "on"):
            return True
        if value.strip().lower() in ("0", "false", "no", "off", ""):
            return False
        raise ValueError(f"not a boolean: {value!r}")
    return bool(value)


_CAST = {"integer": int, "number": float, "boolean": _bool, "string": str}


def check_parameters(parameters, values):
    """All parameter values of a job: `values` over the defaults, checked as the server does.

    `parameters` are the job's parameter definitions (type, default, choices,
    minimum, maximum). Raises ValueError for unknown names, missing values,
    values outside the choices or the range.
    """
    parameters = parameters or {}
    unknown = sorted(set(values) - set(parameters))
    if unknown:
        raise ValueError(f"unknown parameter(s) {unknown}; this job takes {sorted(parameters)}")
    out = {}
    for name, p in parameters.items():
        value = values.get(name, p.get("default"))
        if value is None:
            raise ValueError(f"parameter {name!r} needs a value")
        cast = _CAST.get(p.get("type"))
        if cast is not None:
            try:
                value = cast(value)
            except (TypeError, ValueError) as e:
                raise ValueError(f"parameter {name!r}: {value!r} is not a {p.get('type')}") from e
        choices = p.get("choices") or []
        if choices and value not in choices:
            raise ValueError(f"parameter {name!r}: {value!r} is not one of {choices}")
        lo, hi = p.get("minimum"), p.get("maximum")
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            raise ValueError(f"parameter {name!r}: {value} is outside [{lo}, {hi}]")
        out[name] = value
    return out


def describe_parameter(name, p):
    """One line: name, default, unit, choices or range, title and description."""
    unit = f" {p['unit']}" if p.get("unit") else ""
    text = f"{name}={p.get('default')!r}{unit}"
    if p.get("choices"):
        text += f"  one of {list(p['choices'])}"
    elif p.get("minimum") is not None or p.get("maximum") is not None:
        lo = "" if p.get("minimum") is None else f"{p['minimum']:g}"
        hi = "" if p.get("maximum") is None else f"{p['maximum']:g}"
        text += f"  [{lo}..{hi}]"
    text += f"  ({p.get('type')})"
    label = " - ".join(s for s in (p.get("title"), p.get("description")) if s)
    if label:
        text += f"  {label}"
    if p.get("ui") == "hidden":
        text += "  [advanced]"
    return text


# --------------------------------------------------------------------------- #
# macros                                                                       #
# --------------------------------------------------------------------------- #
class Macro:
    """One macro saved on the microscope; call it like a function.

    `Macro(position="shut")` runs it with these values (the rest at their
    defaults) and waits until it ended; `wait=False` returns at once with the
    run id. `parameters` holds the definitions, `defaults` the default values.
    """

    def __init__(self, manager, entry):
        self._manager = manager
        self.name = entry["name"]
        self.title = entry.get("title") or self.name
        self.description = entry.get("description", "")
        self.parameters = dict(entry.get("parameters") or {})
        self.__doc__ = self.help()

    @property
    def defaults(self):
        return {k: p.get("default") for k, p in self.parameters.items()}

    def check(self, **values):
        """All values this run would use; raises ValueError like the server would."""
        return check_parameters(self.parameters, values)

    def __call__(self, wait=True, timeout=120, poll=0.2, confirmed=False, **values):
        return self._manager.runMacro(self.name, wait=wait, timeout=timeout, poll=poll,
                                      confirmed=confirmed, _macro=self, **values)

    run = __call__

    def curl(self, **values):
        """The cURL command that runs this macro with these values."""
        return self._manager.curlForMacro(self.name, _macro=self, **values)

    def signature(self):
        args = ", ".join(f"{k}={p.get('default')!r}" for k, p in self.parameters.items()
                         if p.get("ui") != "hidden")
        return f"{self.name}({args})"

    def help(self):
        lines = [self.signature(), "", self.title]
        if self.description:
            lines.append(self.description)
        if self.parameters:
            lines += ["", "Parameters:"]
            lines += [f"  {describe_parameter(k, p)}" for k, p in self.parameters.items()]
        return "\n".join(lines)

    def __repr__(self):
        return f"<Macro {self.signature()}>"

    def __str__(self):
        return self.help()


class MacroSet(Mapping):
    """The macros saved on the microscope, by file name.

    `macros["Shutter_turret"]` or `macros.Shutter_turret` (tab completion works
    in notebooks); `print(macros)` lists them with their parameters.
    """

    def __init__(self, macros):
        self._macros = {m.name: m for m in macros}

    def __getitem__(self, name):
        try:
            return self._macros[name]
        except KeyError:
            raise KeyError(f"no macro {name!r} on this microscope; there are "
                           f"{sorted(self._macros)}") from None

    def __iter__(self):
        return iter(self._macros)

    def __len__(self):
        return len(self._macros)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return self[name]
        except KeyError as e:
            raise AttributeError(str(e)) from None

    def __dir__(self):
        return sorted(set(super().__dir__()) | set(self._macros))

    def __repr__(self):
        if not self._macros:
            return "<no macros saved on this microscope>"
        return "\n".join(m.signature() for m in self._macros.values())


# --------------------------------------------------------------------------- #
# manager                                                                      #
# --------------------------------------------------------------------------- #
class aufgabenManager(object):
    """Jobs and macros of the AufgabenController."""

    def __init__(self, parent):
        self.parent = parent

    def _url(self, func):
        return f"{self.parent.base_uri}/AufgabenController/{func}"

    def _get(self, func, **params):
        try:
            return self.parent.get_json(self._url(func), payload=params)
        except requests.HTTPError as e:
            raise _server_error(e) from None

    def _post(self, func, body):
        try:
            return self.parent.post_json(self._url(func), payload=body)
        except requests.HTTPError as e:
            raise _server_error(e) from None

    # -- macros -------------------------------------------------------------------
    def listMacros(self):
        """Saved macros: [{name, title, description, parameters}, ...]"""
        return self._get("listAufgabenMacros")

    @property
    def macros(self):
        """The saved macros as callable objects (read fresh on every access)."""
        return MacroSet(Macro(self, e) for e in self.listMacros())

    def getMacro(self, name):
        return self.macros[name]

    def describeMacro(self, name):
        """Signature, description and parameters of a macro, as text."""
        return self.getMacro(name).help()

    def listMacroTemplates(self):
        """Bundled example macros: load one with getJob(name), adapt it, saveJob it with
        metadata.macro set and a new name."""
        return self._get("listAufgabenMacroTemplates")

    def runMacro(self, name, parameters=None, confirmed=False, wait=True, timeout=120, poll=0.2,
                 _macro=None, **values):
        """Run the saved macro `name`, e.g. runMacro("Shutter_turret", position="shut").

        Values come as keywords or as the `parameters` dict; the others keep
        their defaults. They are checked before anything is sent. `wait` blocks
        until the run ended and returns its final status (raises AufgabenError
        when it failed or was aborted, TimeoutError after `timeout` s, which
        also aborts it); `wait=False` returns {run_id, folder} at once.
        `confirmed` accepts ask-first steps (homing, objective change).
        """
        values = {**(parameters or {}), **values}
        macro = _macro or self.getMacro(name)
        macro.check(**values)
        started = self._post("runAufgabenMacro", {"name": name, "parameters": values,
                                                   "confirmed": bool(confirmed)})
        if not wait:
            return started
        return self.waitForRun(started.get("run_id"), timeout=timeout, poll=poll)

    def curlForMacro(self, name, _macro=None, **values):
        """The cURL command that runs macro `name` with `values`.

        Only the given values go into it; the others stay whatever the macro's
        defaults are when the command runs, so retuning the macro in ImSwitch
        (e.g. a shutter's timing) does not need a new command.
        """
        macro = _macro or self.getMacro(name)
        checked = macro.check(**values)
        body = {"name": name, "parameters": {k: checked[k] for k in values},
                "confirmed": False}
        return (f"curl -sk -X POST {shlex.quote(self._url('runAufgabenMacro'))} "
                f"-H 'Content-Type: application/json' -d {shlex.quote(json.dumps(body))}")

    # -- what a job can do ------------------------------------------------------
    def getCatalog(self):
        """Every control node and task of this microscope with its JSON schema."""
        return self._get("getAufgabenCatalog")

    def listTasks(self, category=None, available_only=False):
        """[{id, title, category, kind, available, parameters}, ...]; `category` filters,
        e.g. "Illumination", "Stage", "Flow"."""
        out = []
        for e in self.getCatalog():
            if category and e.get("category", "").lower() != category.lower():
                continue
            if available_only and e.get("available") is False:
                continue
            out.append({"id": e["id"], "title": e.get("title"), "category": e.get("category"),
                        "kind": e.get("kind"), "available": e.get("available", True),
                        "parameters": list((e.get("schema") or {}).get("properties", {}))})
        return out

    def describeTask(self, task_id):
        """Title, description, parameters (type, default, unit, choices) and flags of a task."""
        entry = next((e for e in self.getCatalog() if e["id"] == task_id), None)
        if entry is None:
            raise KeyError(f"no task {task_id!r}; see listTasks()")
        schema = entry.get("schema") or {}
        required = set(schema.get("required", []))
        lines = [f"{entry['id']} ({entry.get('kind')}, {entry.get('category')}): "
                 f"{entry.get('title', '')}"]
        if entry.get("description"):
            lines.append(entry["description"])
        if entry.get("available") is False:
            lines.append(f"NOT AVAILABLE here, missing: {entry.get('missing')}")
        lines += ["", "Parameters:"]
        for name, prop in schema.get("properties", {}).items():
            kind = prop.get("type") or "/".join(
                a.get("type", "?") for a in prop.get("anyOf", []) if a.get("type") != "null")
            text = f"  {name}: {kind or 'object'}"
            if name in required:
                text += ", required"
            elif "default" in prop:
                text += f" = {prop['default']!r}"
            if prop.get("x-unit"):
                text += f" [{prop['x-unit']}]"
            if prop.get("enum"):
                text += f"  one of {prop['enum']}"
            if prop.get("description"):
                text += f"  - {prop['description']}"
            lines.append(text)
        flags = {k: v for k, v in (entry.get("flags") or {}).items() if v}
        if flags:
            lines += ["", f"Flags: {flags}"]
        return "\n".join(lines)

    def getJobSchema(self):
        return self._get("getAufgabenJobSchema")

    # -- job documents -----------------------------------------------------------
    def listJobs(self):
        """Saved jobs and bundled examples: [{name, source, file}, ...]"""
        return self._get("listAufgabenJobs")

    def getJob(self, name):
        return self._get("getAufgabenJob", name=name)

    def saveJob(self, job):
        """Save (or overwrite) a job under its name; set ``job["metadata"]["macro"] = True``
        to make it a macro."""
        return self._post("saveAufgabenJob", job)

    def deleteJob(self, name):
        return self._get("deleteAufgabenJob", name=name)

    def validateJob(self, job):
        """{ok, errors, warnings, ask_first, ...} without running anything."""
        return self._post("validateAufgabenJob", job)

    def importUseq(self, sequence):
        """A job from a useq-schema MDASequence (dict)."""
        return self._post("importAufgabenUseq", sequence)

    def exportUseq(self, job):
        return self._post("exportAufgabenUseq", job)

    # -- runs ---------------------------------------------------------------------
    def startJob(self, job, parameters=None, confirmed=False, wait=False, timeout=None,
                 poll=0.5, **values):
        """Start a job (a dict, or the name of a saved one). `wait=True` blocks like runMacro."""
        if isinstance(job, str):
            job = self.getJob(job)
        values = {**(parameters or {}), **values}
        check_parameters(job.get("parameters"), values)
        started = self._post("startAufgabenJob", {"job": job, "parameters": values,
                                                  "confirmed": bool(confirmed)})
        if not wait:
            return started
        return self.waitForRun(started.get("run_id"), timeout=timeout, poll=poll)

    def getStatus(self):
        """{run_id, job, state, message, node, frames, path, elapsed_s, question, variables}"""
        return self._get("getAufgabenStatus")

    def waitForRun(self, run_id=None, timeout=None, poll=0.5, on_progress=None,
                   abort_on_timeout=True):
        """Wait until run `run_id` (None: the current one) ended; its final status.

        Raises AufgabenError when it ended other than "finished", TimeoutError
        after `timeout` s (and aborts it unless `abort_on_timeout` is False).
        `on_progress(status)` is called on every poll; a pending question is in
        status["question"], answer it with answerQuestion().
        """
        t0 = time.time()
        while True:
            status = self.getStatus()
            if run_id is None:
                run_id = status.get("run_id")
            if status.get("run_id") != run_id:
                raise AufgabenError(f"run {run_id} was replaced by {status.get('run_id')} "
                                    f"before its end could be read", status)
            if on_progress:
                on_progress(status)
            state = status.get("state")
            if state not in ACTIVE_STATES:
                if state == "finished":
                    return status
                raise AufgabenError(f"{status.get('job')} ended {state}: "
                                    f"{status.get('message') or 'no message'}", status)
            if timeout is not None and time.time() - t0 > timeout:
                if abort_on_timeout:
                    self.abort()
                raise TimeoutError(f"{status.get('job')} still {state} after {timeout} s"
                                   + (", aborted" if abort_on_timeout else ""))
            time.sleep(poll)

    def pause(self):
        return self._get("pauseAufgabenJob")

    def resume(self):
        return self._get("resumeAufgabenJob")

    def finish(self):
        """Stop before the next step and keep what was written."""
        return self._get("finishAufgabenJob")

    def abort(self, force=False):
        """Stop as aborted; `force` also stops the stage and switches all light off."""
        return self._get("abortAufgabenJob", force=force)

    def answerQuestion(self, answer):
        return self._get("answerAufgabenQuestion", answer=answer)

    def getTimeline(self, since=0):
        return self._get("getAufgabenTimeline", since=since)

    def listRuns(self, limit=50):
        """Recent runs with a folder: [{folder, job, state, frames}, ...]"""
        return self._get("listAufgabenRuns", limit=limit)


def _server_error(e):
    """AufgabenError with the server's `detail` (FastAPI) instead of a bare status code."""
    response = getattr(e, "response", None)
    detail = getattr(e, "detail", None)
    if detail is None and response is not None:
        detail = server_detail(response)
    code = response.status_code if response is not None else getattr(e, "status", None)
    return AufgabenError(f"HTTP {code or '?'}: {detail or e}", status=code, detail=detail,
                         endpoint=getattr(e, "endpoint", None), response=response)
