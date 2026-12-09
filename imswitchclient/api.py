"""Every function of the connected ImSwitch, built from the API description it serves.

The managers (`client.positionersManager`, ...) wrap the common calls with some
logic of their own (waiting for a move, decoding an image). `client.api` has all
of them, exactly as the connected server offers them, with the server's own
documentation::

    client.api                                        # controllers, and how many functions each has
    client.api.PositionerController                   # its functions, with parameters and summaries
    help(client.api.PositionerController.movePositioner)
    client.api.PositionerController.movePositioner(axis="X", dist=100)
    client.api.search("exposure")                     # functions that mention it
    client.api.version()                              # functions outside the controllers

Calling a function sends only the arguments you pass; the server fills in its
defaults for the rest (the signature shows them). JSON answers come back as
Python objects, images as numpy arrays, text as str. Pass `_timeout=` (seconds)
for a call that takes longer than 30 s.
"""

import difflib
import inspect
import io
import keyword
from urllib.parse import quote

_STREAMING = ("multipart/x-mixed-replace", "text/event-stream")


# --------------------------------------------------------------------------- #
# reading the OpenAPI description                                               #
# --------------------------------------------------------------------------- #
def endpoints_by_controller(spec):
    """{controller: {function, ...}} from the server's OpenAPI description."""
    out = {}
    for path in (spec or {}).get("paths", {}):
        parts = path.strip("/").split("/")
        if len(parts) >= 3 and parts[0] == "api":
            out.setdefault(parts[1], set()).add(parts[2])
    return out


def _resolve(spec, schema):
    """`schema` with its $ref followed."""
    for _ in range(10):
        if not (isinstance(schema, dict) and "$ref" in schema):
            break
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec.get("components", {}).get("schemas", {}).get(name, {})
    return schema or {}


def _type_text(schema):
    """A short Python-like type for a JSON schema: 'float', 'str | None', 'list of int'."""
    schema = schema or {}
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " | ".join(dict.fromkeys(_type_text(s) for s in schema[key]))
    if "enum" in schema:
        return " | ".join(repr(v) for v in schema["enum"])
    kind = schema.get("type")
    if kind == "array":
        if "prefixItems" in schema:
            return "(" + ", ".join(_type_text(s) for s in schema["prefixItems"]) + ")"
        return f"list of {_type_text(schema['items'])}" if schema.get("items") else "list"
    if kind == "object":
        return "dict"
    return {"string": "str", "number": "float", "integer": "int", "boolean": "bool",
            "null": "None"}.get(kind, kind or "any")


class _Param:
    """One argument of an endpoint: `where` is 'query', 'path', 'field' (of a JSON body
    object) or 'body' (the whole JSON body)."""

    def __init__(self, name, where, required, default, type_text, description=None):
        self.name, self.where, self.required = name, where, required
        self.default, self.type_text, self.description = default, type_text, description


class _Endpoint:
    def __init__(self, spec, path, methods):
        self.path = path
        self.method = "post" if "post" in methods else "get"
        op = methods[self.method]
        self.description = inspect.cleandoc(op.get("description") or op.get("summary") or "")
        self.params = []
        for q in op.get("parameters", []):
            if q.get("in") not in ("query", "path"):
                continue
            schema = q.get("schema", {})
            self.params.append(_Param(q["name"], q["in"], bool(q.get("required")),
                                      schema.get("default", inspect.Parameter.empty),
                                      _type_text(schema), q.get("description")))
        body = op.get("requestBody")
        if body:
            schema = body.get("content", {}).get("application/json", {}).get("schema", {})
            model = _resolve(spec, schema)
            if model.get("type") == "object" and model.get("properties"):
                required = set(model.get("required", []))
                for name, prop in model["properties"].items():
                    self.params.append(_Param(name, "field", name in required,
                                              prop.get("default", inspect.Parameter.empty),
                                              _type_text(prop), prop.get("description")))
            else:
                # FastAPI titles a lone body argument after its name: "Job" for `job`
                title = schema.get("title") or ""
                name = title[:1].lower() + title[1:] if title.isidentifier() else "body"
                if name in {p.name for p in self.params} or keyword.iskeyword(name):
                    name = "body"
                self.params.append(_Param(name, "body", bool(body.get("required")),
                                          inspect.Parameter.empty, _type_text(schema)))
        self.by_name = {p.name: p for p in self.params}

    def signature(self):
        ok = [p for p in self.params if p.name.isidentifier() and not keyword.iskeyword(p.name)]
        ordered = ([p for p in ok if p.required and p.default is inspect.Parameter.empty]
                   + [p for p in ok if not (p.required and p.default is inspect.Parameter.empty)])
        params = [inspect.Parameter(
            p.name, inspect.Parameter.POSITIONAL_OR_KEYWORD,
            default=(inspect.Parameter.empty if p.required and p.default is inspect.Parameter.empty
                     else (None if p.default is inspect.Parameter.empty else p.default)))
            for p in ordered]
        if len(ok) < len(self.params):     # names Python cannot spell: pass them as **{...}
            params.append(inspect.Parameter("other", inspect.Parameter.VAR_KEYWORD))
        return inspect.Signature(params)


def _doc(endpoint, url):
    lines = [endpoint.description or "(no description)", ""]
    if endpoint.params:
        lines += ["Parameters", "----------"]
        for p in endpoint.params:
            line = f"{p.name} : {p.type_text}"
            if p.required:
                line += ", required"
            elif p.default is not inspect.Parameter.empty:
                line += f", default {p.default!r}"
            lines.append(line)
            if p.description:
                lines.append(f"    {p.description}")
        lines.append("")
    lines.append(f"{endpoint.method.upper()} {url}")
    return "\n".join(lines)


def _summary(text):
    first = (text or "").strip().split("\n\n", 1)[0].replace("\n", " ").strip()
    return first if len(first) <= 100 else first[:97] + "..."


def _short_signature(fn, width=90):
    text = f"{fn.__name__}{fn.__signature__}"
    return text if len(text) <= width else text[:width - 4] + "...)"


# --------------------------------------------------------------------------- #
# calling                                                                       #
# --------------------------------------------------------------------------- #
def _query_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def _decode(response):
    ctype = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if not response.content:
        return None
    if ctype == "application/json" or ctype.endswith("+json"):
        return response.json()
    if ctype.startswith("image/"):
        try:
            import numpy as np
            import PIL.Image
            return np.array(PIL.Image.open(io.BytesIO(response.content)))
        except Exception:
            return response.content
    if ctype.startswith("text/"):
        return response.text
    return response.content


def _make_function(api, owner, name, endpoint):
    signature = endpoint.signature()
    qualname = f"{owner}.{name}" if owner else name

    def call(*args, **kwargs):
        timeout = kwargs.pop("_timeout", 30)
        try:
            bound = signature.bind(*args, **kwargs)
        except TypeError as e:
            raise TypeError(_explain(qualname, endpoint, e, kwargs)) from None
        arguments = dict(bound.arguments)
        arguments.update(arguments.pop("other", {}))
        return api._call(endpoint, arguments, timeout)

    call.__name__ = name
    call.__qualname__ = qualname
    call.__signature__ = signature
    call.__doc__ = _doc(endpoint, api._url(endpoint.path))
    call.__module__ = "imswitchclient.api"
    call.endpoint = endpoint.path.split("/api/", 1)[-1]
    call.summary = _summary(endpoint.description)
    return call


def _explain(qualname, endpoint, error, kwargs):
    message = f"{qualname}(): {error}"
    names = [p.name for p in endpoint.params]
    unknown = [k for k in kwargs if k not in endpoint.by_name]
    for k in unknown:
        close = difflib.get_close_matches(k, names, n=1)
        if close:
            message += f"; did you mean {close[0]!r}?"
    return message + f"\nIts parameters: {', '.join(names) or 'none'}"


# --------------------------------------------------------------------------- #
# the objects you browse                                                        #
# --------------------------------------------------------------------------- #
class Controller:
    """The functions of one ImSwitch controller, as attributes (tab completion works)."""

    def __init__(self, name, functions):
        self._name = name
        self._functions = dict(sorted(functions.items()))
        for fname, fn in self._functions.items():
            if fname.isidentifier() and not hasattr(Controller, fname):
                setattr(self, fname, fn)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        close = difflib.get_close_matches(name, list(self._functions), n=3)
        raise AttributeError(f"{self._name} has no function {name!r}"
                             + (f"; did you mean {', '.join(close)}?" if close else ""))

    def __getitem__(self, name):
        return self._functions[name]

    def __dir__(self):
        return list(self._functions)

    def __iter__(self):
        return iter(self._functions.values())

    def __len__(self):
        return len(self._functions)

    def __repr__(self):
        lines = [f"{self._name}: {len(self)} functions"]
        for fn in self._functions.values():
            lines.append(f"  {_short_signature(fn)}")
            if fn.summary:
                lines.append(f"      {fn.summary}")
        return "\n".join(lines)


class Matches(list):
    """Functions found by `Api.search`; each item is the function itself."""

    def __repr__(self):
        if not self:
            return "no matches"
        return "\n".join(f"{fn.__qualname__}{_short_signature(fn)[len(fn.__name__):]}\n"
                         f"    {fn.summary}" for fn in self)


class Api:
    """All functions of the connected ImSwitch; see the module documentation."""

    def __init__(self, client, spec):
        self._client = client
        self._build(spec)

    def _build(self, spec):
        for name in list(getattr(self, "_controllers", {})) + list(getattr(self, "_general", {})):
            self.__dict__.pop(name, None)
        self._spec = spec or {"paths": {}}
        grouped, general = {}, {}
        for path, methods in self._spec.get("paths", {}).items():
            parts = path.strip("/").split("/")
            if parts[0] != "api" or len(parts) < 2 or not ({"get", "post"} & set(methods)):
                continue
            if len(parts) == 2:
                if "{" not in parts[1]:
                    general[parts[1]] = _Endpoint(self._spec, path, methods)
                continue
            controller, function = parts[1], parts[2]
            if "{" in function or any("{" not in p for p in parts[3:]):
                continue
            grouped.setdefault(controller, {}).setdefault(
                function, _Endpoint(self._spec, path, methods))
        self._controllers = {
            name: Controller(name, {f: _make_function(self, name, f, ep) for f, ep in fns.items()})
            for name, fns in sorted(grouped.items())}
        # a controller's root path (/api/FileManager) is not a function of its own
        self._general = {f: _make_function(self, None, f, ep) for f, ep in sorted(general.items())
                         if f not in grouped}
        for name, obj in list(self._controllers.items()) + list(self._general.items()):
            if name.isidentifier() and not hasattr(Api, name):
                setattr(self, name, obj)

    # -- browsing --------------------------------------------------------------
    @property
    def controllers(self):
        """{name: Controller}"""
        return dict(self._controllers)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        close = difflib.get_close_matches(name, list(self._controllers) + list(self._general), n=3)
        raise AttributeError(
            f"This ImSwitch has no {name}: it is not loaded in this microscope's setup, or not "
            f"part of this ImSwitch version." + (f" Did you mean {', '.join(close)}?" if close else ""))

    def __getitem__(self, name):
        """api["PositionerController"], api["PositionerController.movePositioner"], api["version"]"""
        controller, _, function = name.partition(".")
        if function:
            return self._controllers[controller][function]
        return self._controllers.get(name) or self._general[name]

    def __dir__(self):
        return list(self._controllers) + list(self._general) + ["controllers", "search", "refresh"]

    def __iter__(self):
        return iter(self._controllers.values())

    def __len__(self):
        return sum(len(c) for c in self._controllers.values()) + len(self._general)

    def __repr__(self):
        lines = [f"ImSwitch API at {self._client.base_uri}: {len(self._controllers)} controllers, "
                 f"{len(self)} functions"]
        width = max((len(n) for n in self._controllers), default=0)
        lines += [f"  {name:<{width}}  {len(c):>3}" for name, c in self._controllers.items()]
        if self._general:
            lines.append("  and: " + ", ".join(f"{n}()" for n in self._general))
        lines.append("client.api.<Controller> lists its functions; help(client.api.<Controller>."
                     "<function>) explains one; client.api.search('text') finds them.")
        return "\n".join(lines)

    def search(self, text):
        """Functions whose name or description contains `text` (case ignored); name
        matches first."""
        needle = text.lower()
        functions = [fn for c in self._controllers.values() for fn in c] + list(self._general.values())
        by_name = [fn for fn in functions if needle in fn.__name__.lower()]
        by_doc = [fn for fn in functions if fn not in by_name and needle in (fn.__doc__ or "").lower()]
        return Matches(by_name + by_doc)

    def refresh(self):
        """Read the server's API description again (after ImSwitch restarted with another setup)."""
        spec = self._client.get_json(self._client.base_swagger_uri)
        self._client._openapi = spec
        self._build(spec)
        return self

    # -- calling ---------------------------------------------------------------
    def _url(self, path):
        if path.startswith("/api/"):
            return self._client.base_uri + path[len("/api"):]
        return self._client.base_root_uri + path

    def _call(self, endpoint, arguments, timeout):
        query, path_values, body = {}, {}, None
        for name, value in arguments.items():
            param = endpoint.by_name[name]
            if param.where == "query":
                query[name] = _query_value(value)
            elif param.where == "path":
                path_values[name] = quote(str(value), safe="/")
            elif param.where == "field":
                body = {} if body is None else body
                body[name] = value
            else:
                body = value
        path = endpoint.path
        for name, value in path_values.items():
            path = path.replace("{" + name + "}", value)
        response = self._client.request(endpoint.method.upper(), self._url(path), params=query,
                                        json=body, timeout=timeout, stream=True)
        ctype = response.headers.get("content-type", "")
        if any(ctype.startswith(s) for s in _STREAMING):
            response.close()
            raise ValueError(f"{endpoint.path} streams ({ctype.split(';')[0]}) and does not end; "
                             f"use client.recordingManager.startVideoStream() for video.")
        return _decode(response)
