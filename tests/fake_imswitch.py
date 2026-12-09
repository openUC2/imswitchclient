"""A small ImSwitch stand-in for tests: real HTTP on 127.0.0.1, no microscope.

It serves an OpenAPI description at ``/imswitch/openapi.json`` (by default `SPEC`,
a few controllers shaped like the real ones) and answers ``/imswitch/api/...`` calls
from `routes`: {"LaserController/getLaserNames": value or callable(params, body)}.
A callable may return ``(status, payload)`` to answer with an error. Unknown
endpoints get FastAPI's 404. Every call is kept in `calls` as
``(method, endpoint, params, body)``.

    with FakeImSwitch(routes={...}) as server:
        client = ImSwitchClient(server.url)
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


def _q(name, schema, required=False):
    return {"name": name, "in": "query", "required": required, "schema": schema}


_STR = {"type": "string"}
_OPT_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}


def _get(description, *params):
    return {"get": {"description": description, "parameters": list(params),
                    "responses": {"200": {"content": {"application/json": {}}}}}}


SPEC = {
    "openapi": "3.1.0",
    "info": {"title": "FastAPI", "version": "0.1.0"},
    "servers": [{"url": "/imswitch"}],
    "paths": {
        "/api/version": _get("ImSwitch version."),
        "/api/LaserController/getLaserNames": _get("Names of the lasers."),
        "/api/LaserController/getLaserValue": _get("Value of a laser.", _q("laserName", _STR)),
        "/api/LaserController/getLaserActive": _get("Whether a laser is on.", _q("laserName", _STR)),
        "/api/LaserController/setLaserValue": _get(
            "Sets the value of the specified laser, in the units that the laser uses.",
            _q("laserName", _STR), _q("value", {"type": "number"})),
        "/api/PositionerController/getPositionerNames": _get("Names of the positioners."),
        "/api/PositionerController/getPositionerPositions": _get("Positions of all positioners."),
        "/api/PositionerController/movePositioner": _get(
            "Moves the specified positioner axis by the specified number of\nmicrometers.",
            _q("positionerName", _OPT_STR), _q("axis", {"type": "string", "default": "X"}),
            _q("dist", {"anyOf": [{"type": "number"}, {"type": "null"}]}),
            _q("isAbsolute", {"type": "boolean", "default": False}),
            _q("isBlocking", {"type": "boolean", "default": False}),
            _q("speed", {"type": "number"})),
        "/api/SettingsController/getDetectorNames": _get("Names of the detectors."),
        "/api/SettingsController/getDetectorParameters": _get(
            "Parameters of the current detector.", _q("detectorName", _OPT_STR)),
        "/api/SettingsController/setDetectorExposureTime": _get(
            "Sets the exposure time.", _q("detectorName", _STR, True),
            _q("exposureTime", {"type": "number"}, True)),
        "/api/RecordingController/snapNumpyToFastAPI": _get(
            "Taking a snap and return it as a FastAPI Response object.",
            _q("detectorName", _STR), _q("resizeFactor", {"type": "number", "default": 1})),
        "/api/LiveViewController/getLiveViewActive": _get("Whether a stream runs."),
        "/api/LiveViewController/startLiveView": {"post": {
            "description": "Start live streaming for a specific detector.",
            "parameters": [_q("detectorName", _OPT_STR),
                           _q("protocol", {"type": "string", "default": "jpeg"}),
                           _q("force", {"type": "boolean", "default": False})],
            "requestBody": {"content": {"application/json": {"schema": {
                "anyOf": [{"type": "object", "additionalProperties": True}, {"type": "null"}],
                "title": "Params"}}}}}},
        "/api/ObjectiveController/getCurrentObjective": _get("Slot and name of the objective."),
        "/api/AufgabenController/getAufgabenStatus": _get("State of the current run."),
        "/api/AufgabenController/listAufgabenMacros": _get("Saved macros."),
        "/api/AufgabenController/runAufgabenMacro": {"post": {
            "description": "Start a saved macro by its file name.",
            "requestBody": {"required": True, "content": {"application/json": {"schema": {
                "$ref": "#/components/schemas/RunAufgabenMacroRequest"}}}}}},
        "/api/AufgabenController/saveAufgabenJob": {"post": {
            "description": "Save a job under its name.",
            "requestBody": {"required": True, "content": {"application/json": {"schema": {
                "type": "object", "additionalProperties": True, "title": "Job"}}}}}},
        "/api/FileManager": _get("List the data folder."),
        "/api/FileManager/download/{path}": {"get": {
            "description": "Download a file.",
            "parameters": [{"name": "path", "in": "path", "required": True, "schema": _STR}]}},
    },
    "components": {"schemas": {
        "RunAufgabenMacroRequest": {
            "type": "object", "required": ["name"],
            "properties": {
                "name": {"type": "string", "title": "Name"},
                "parameters": {"type": "object", "default": {}},
                "confirmed": {"type": "boolean", "default": False}}}}},
}


class FakeImSwitch:
    def __init__(self, routes=None, spec=SPEC, root="/imswitch"):
        self.routes = dict(routes or {})
        self.spec = spec
        self.root = root
        self.calls = []
        self._server = None

    @property
    def port(self):
        return self._server.server_address[1]

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}{self.root}/api"

    def last(self, endpoint):
        return next(c for c in reversed(self.calls) if c[1] == endpoint)

    def start(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status, payload, content_type="application/json"):
                data = payload if isinstance(payload, bytes) else (
                    payload.encode() if isinstance(payload, str) and content_type != "application/json"
                    else json.dumps(payload).encode())
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _handle(self, method):
                parts = urlsplit(self.path)
                params = {k: v[0] for k, v in parse_qs(parts.query).items()}
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                if parts.path == fake.root + "/openapi.json" and fake.spec is not None:
                    return self._send(200, fake.spec)
                prefix = fake.root + "/api/"
                if not parts.path.startswith(prefix):
                    return self._send(404, "Not Found", "text/plain")
                endpoint = parts.path[len(prefix):]
                fake.calls.append((method, endpoint, params, body))
                if endpoint not in fake.routes:
                    return self._send(404, {"detail": "Not Found"})
                answer = fake.routes[endpoint]
                if callable(answer):
                    answer = answer(params, body)
                if isinstance(answer, tuple) and len(answer) == 2 and isinstance(answer[0], int):
                    status, payload = answer
                else:
                    status, payload = 200, answer
                if isinstance(payload, Raw):
                    return self._send(status, payload.data, payload.content_type)
                return self._send(status, payload)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.02},
                         daemon=True).start()
        return self

    def stop(self):
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


class Raw:
    """A non-JSON answer: `data` bytes (or text) sent as `content_type`."""

    def __init__(self, data, content_type):
        self.data = data.encode() if isinstance(data, str) else data
        self.content_type = content_type
