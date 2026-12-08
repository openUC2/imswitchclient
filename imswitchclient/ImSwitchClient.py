import difflib
import logging
import os
import re
import warnings
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import InsecureRequestWarning

from .errors import ImSwitchError, ImSwitchConnectionError, error_from_response  # noqa: F401
from .positionersManager import positionersManager
from .recordingManager import recordingManager
from .lasersManager import lasersManager
from .histoscanManager import histoscanManager
from .experimentController import ExperimentController
from .mdaController import mdaController
from .objectiveController import objectiveController
from .ledMatrixManager import ledMatrixManager
from .settingsManager import settingsManager
from .readnoiseManager import readnoiseManager
from .viewManager import viewManager
from .communicationManager import communicationManager
from .uc2ConfigManager import uc2ConfigManager
from .liveViewManager import liveViewManager
from .autofocusManager import autofocusManager
from .aufgabenManager import aufgabenManager
from .socketClient import socketClient

DEFAULT_ROUTE = "/imswitch/api"
DEFAULT_PORT = 8001
# Seconds to wait for a connection to open; reading the answer has its own timeout.
CONNECT_TIMEOUT = 5.0


def _timeouts(timeout):
    """(connect, read) timeouts for requests: a short connect timeout, so an address
    that does not answer fails fast, while slow calls (blocking moves) keep theirs."""
    if timeout is None or isinstance(timeout, tuple):
        return (CONNECT_TIMEOUT, timeout) if timeout is None else timeout
    return (min(CONNECT_TIMEOUT, timeout), timeout)


def _endpoints_by_controller(spec):
    """{controller: {function, ...}} from the server's OpenAPI description."""
    out = {}
    for path in (spec or {}).get("paths", {}):
        parts = path.strip("/").split("/")
        if len(parts) >= 3 and parts[0] == "api":
            out.setdefault(parts[1], set()).add(parts[2])
    return out


def parseBaseUrl(url, defaultRoute=DEFAULT_ROUTE):
    """Split a base URL into (host, port, isHttps, route).

    Takes whatever you can copy out of the browser's address bar::

        http://192.168.178.76/imswitch/api/docs -> ('192.168.178.76', 80, False, '/imswitch/api')
        http://100.100.43.118:8001             -> ('100.100.43.118', 8001, False, '/imswitch/api')
        https://imswitch.openuc2.com           -> ('imswitch.openuc2.com', 443, True, '/imswitch/api')
    """
    parts = urlsplit(url if "://" in url else f"http://{url}")
    isHttps = parts.scheme == "https"
    route = parts.path.rstrip("/")
    for suffix in ("/docs", "/redoc", "/openapi.json"):
        if route.endswith(suffix):
            route = route[: -len(suffix)]
    port = parts.port or (443 if isHttps else 80)
    return parts.hostname, port, isHttps, route or defaultRoute


class ImSwitchClient(object):
    def __init__(self, host=None, isHttps=None, port=None, route=None, socket_port=None):
        """Connect to an ImSwitch server.

        `host` may be a full URL, which is the least error-prone way to reach a
        server that is not on the default port::

            ImSwitchClient("http://192.168.178.76/imswitch/api")  # Docker/Caddy on port 80
            ImSwitchClient("http://100.100.43.118:8001")          # local instance
            ImSwitchClient("imswitch.openuc2.com")                # host only -> port 8001
            ImSwitchClient()                                      # $IMSWITCH_API_URL, else localhost:8001

        A plain host name keeps the historical defaults (port 8001, http). A URL
        without a port uses the scheme's port (80/443). Explicit `isHttps`,
        `port` and `route` arguments always win over what the URL says.
        `socket_port` defaults to the API port - set it when Socket.IO is not
        proxied on the same port.
        """
        url = host if (host and "://" in host) else None
        if url is None and host is None:
            url = os.environ.get("IMSWITCH_API_URL") or None
        if url:
            urlHost, urlPort, urlHttps, urlRoute = parseBaseUrl(url)
        else:
            urlHost, urlPort, urlHttps, urlRoute = host, None, None, None

        self.host = urlHost or "localhost"
        self.isHttps = isHttps if isHttps is not None else bool(urlHttps)
        self.port = port if port is not None else (urlPort or (443 if self.isHttps else DEFAULT_PORT))
        self.route = (route or urlRoute or DEFAULT_ROUTE).rstrip("/")

        # One session for all calls: reuses the connection instead of opening one per call.
        # ImSwitch serves https with a self-signed certificate, so it is not checked; the
        # warning urllib3 would print on every call is silenced for this host only.
        self.session = requests.Session()
        self.session.verify = False
        if self.isHttps:
            warnings.filterwarnings(
                "ignore", category=InsecureRequestWarning,
                message=f"Unverified HTTPS request is being made to host '{re.escape(self.host)}'")
        self._openapi = self.get_json(self.base_swagger_uri)

        logging.info(f"Connecting to microscope at {self.base_uri}")
        
        # register managers
        self.positionersManager = positionersManager(self)
        self.recordingManager = recordingManager(self)
        self.lasersManager = lasersManager(self)
        self.histoscanManager = histoscanManager(self)
        self.experimentController = ExperimentController(self)
        self.mdaController = mdaController(self)
        self.objectiveController = objectiveController(self)
        self.ledMatrixManager = ledMatrixManager(self)
        self.settingsManager = settingsManager(self)
        self.readnoiseManager = readnoiseManager(self)
        self.viewManager = viewManager(self)
        self.communicationManager = communicationManager(self)
        self.uc2ConfigManager = uc2ConfigManager(self)
        self.liveViewManager = liveViewManager(self)
        self.autofocusManager = autofocusManager(self)
        self.aufgabenManager = aufgabenManager(self)

        # initialize Socket.IO client
        try:
            self.socketClient = socketClient(host=self.host,
                                             port=socket_port or self.port,
                                             isHttps=self.isHttps)
        except Exception as e:
            logging.error(f"Failed to connect Socket.IO client: {e}")
            self.socketClient = None
        
    @property
    def base_uri(self):
        scheme = "https" if self.isHttps else "http"
        return f"{scheme}://{self.host}:{self.port}{self.route}"

    @property
    def base_root_uri(self):
        """Server root without the API suffix - serves /data, /jupyter, /openapi.json"""
        base = self.base_uri
        return base[:-4] if base.endswith("/api") else base

    @property
    def base_swagger_uri(self):
        return self.base_root_uri + "/openapi.json"
        
    def _endpoint(self, url):
        """'LaserController/setLaserValue' for a call's URL, for messages."""
        path = url.split("?", 1)[0]
        if path.startswith(self.base_uri + "/"):
            return path[len(self.base_uri) + 1:]
        return path

    def _hint(self, endpoint, status):
        """Why a call found nothing (404): the controller or function is not on this server."""
        index = _endpoints_by_controller(getattr(self, "_openapi", None))
        controller, _, function = endpoint.partition("/")
        if status != 404 or not index or "/" in function:
            return None
        if controller not in index:
            close = difflib.get_close_matches(controller, list(index), n=3)
            return (f"This ImSwitch has no {controller}: it is not loaded in this microscope's "
                    f"setup, or not part of this ImSwitch version."
                    + (f" Similar: {', '.join(close)}." if close else ""))
        if function and function not in index[controller]:
            close = difflib.get_close_matches(function, sorted(index[controller]), n=3)
            return (f"{controller} has no function {function!r}"
                    + (f"; did you mean {', '.join(close)}?" if close else "."))
        return None

    def request(self, method, path, params=None, json=None, headers=None, timeout=30, **kwargs):
        """One HTTP call to the server; returns the `requests.Response`.

        `path` is relative to `base_uri` (e.g. ``"/LaserController/getLaserNames"``) or a
        full URL. An error answer raises `ImSwitchError` with the server's reason.
        """
        url = path if path.startswith("http") else self.base_uri + path
        r = self.session.request(method, url, params=params, json=json, headers=headers or None,
                                 verify=False, timeout=_timeouts(timeout), **kwargs)
        if r.status_code >= 400:
            endpoint = self._endpoint(url)
            raise error_from_response(r, endpoint, self._hint(endpoint, r.status_code))
        return r

    def get_json(self, path, payload={}, headers={}, timeout=30):
        """Perform an HTTP GET request and return the JSON response"""
        return self.request("GET", path, params=payload, headers=headers, timeout=timeout).json()

    def post_json(self, path, payload={}, headers={}, wait_on_task="auto", params=None, timeout=30):
        """Make an HTTP POST request and return the JSON response.

        `params` goes into the query string: FastAPI puts scalar arguments of a
        POST endpoint there, only pydantic-model arguments come from the body.
        """
        return self.request("POST", path, params=params, json=payload, headers=headers,
                            timeout=timeout).json()


