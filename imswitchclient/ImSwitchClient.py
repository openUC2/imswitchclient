import difflib
import logging
import os
import re
import sys
import types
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
from .api import Api, endpoints_by_controller as _endpoints_by_controller
from .summary import summarize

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


# Where ImSwitch usually answers, tried in this order by `connect` and named in the
# error when an address does not answer: Docker on a Raspberry Pi (Caddy, port 80),
# ImSwitch started on a computer (port 8001, http or https), https behind a proxy.
CANDIDATES = (("http", 80), ("http", 8001), ("https", 8001), ("https", 443))
PROBE_TIMEOUT = 2.0


def _base(isHttps, host, port, route=DEFAULT_ROUTE):
    return f"{'https' if isHttps else 'http'}://{host}:{port}{route}"


def _why(exc, timeout=CONNECT_TIMEOUT):
    """(kind, reason) of a failed connection, in words."""
    text = str(exc)
    if isinstance(exc, requests.exceptions.SSLError):
        return "ssl", "the https handshake failed (does it serve plain http?)"
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return "timeout", (f"no answer within {timeout:g} s (is the microscope switched on, "
                           f"and this computer in its network or VPN?)")
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return "slow", "it connected, but did not answer in time"
    if isinstance(exc, ImSwitchError):
        return "not_imswitch", (f"something answers (HTTP {exc.status}), but ImSwitch's API "
                                f"is not at this path")
    if isinstance(exc, ValueError):
        return "not_imswitch", "something answers, but ImSwitch's API is not at this path"
    if any(k in text for k in ("NameResolution", "Name or service not known", "getaddrinfo",
                               "nodename nor servname", "No address associated")):
        return "dns", "the host name is not known (a typo, or a name of another network?)"
    if "refused" in text.lower():
        return "refused", "connection refused: nothing listens on this port"
    if "RemoteDisconnected" in text or "Connection aborted" in text or "reset" in text.lower():
        return "closed", "the server closed the connection (does it expect https?)"
    return "error", text if len(text) < 200 else text[:200] + " ..."


def _probe(base_uri, timeout=PROBE_TIMEOUT):
    """(True, OpenAPI description) if ImSwitch answers at `base_uri`, else (False, (kind, reason))."""
    root = base_uri[:-4] if base_uri.endswith("/api") else base_uri
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", InsecureRequestWarning)
        try:
            r = requests.get(root + "/openapi.json", timeout=(timeout, 30), verify=False)
        except requests.RequestException as e:
            return False, _why(e, timeout)
    if r.status_code != 200:
        return False, ("not_imswitch", f"something answers (HTTP {r.status_code}), but "
                                       f"ImSwitch's API is not at this path")
    try:
        spec = r.json()
    except ValueError:
        spec = None
    if not (isinstance(spec, dict) and "paths" in spec):
        return False, ("not_imswitch", "something answers, but ImSwitch's API is not at this path")
    return True, spec


def _candidates(url):
    """Base URIs to try for `url`: the address as given first, then the usual places."""
    bare = "://" not in url and "/" not in url and ":" not in url
    if bare:
        host, tried = url, []
    else:
        host, port, isHttps, route = parseBaseUrl(url)
        tried = [_base(isHttps, host, port, route), _base(isHttps, host, port)]
    tried += [_base(scheme == "https", host, port) for scheme, port in CANDIDATES]
    return list(dict.fromkeys(tried))


def _find(candidates, timeout=PROBE_TIMEOUT, stop_early=True):
    """(base_uri, spec, tried) of the first candidate where ImSwitch answers.

    `tried` is [(base_uri, reason)] of those that did not. A host that does not answer
    at all (timeout, unknown name) is not asked on its other ports.
    """
    tried = []
    for base_uri in candidates:
        ok, result = _probe(base_uri, timeout)
        if ok:
            return base_uri, result, tried
        kind, reason = result
        tried.append((base_uri, reason))
        if stop_early and kind in ("timeout", "dns"):
            break
    return None, None, tried


_ADDRESS_HELP = ("Use the address you open ImSwitch with in the browser, e.g. "
                 "imswitchclient.connect(\"http://192.168.1.42\") for a Raspberry Pi (port 80), "
                 "or \"http://localhost:8001\" for ImSwitch started on this computer.")


def connect(url=None, timeout=CONNECT_TIMEOUT, **kwargs):
    """Connect to ImSwitch, finding its port and path if `url` leaves them out.

    `url` is what you open ImSwitch with in the browser; a bare host name or IP is
    enough::

        client = imswitchclient.connect("192.168.1.42")       # tries :80, :8001, https
        client = imswitchclient.connect("http://192.168.1.42")
        client = imswitchclient.connect("https://localhost:8001/imswitch/api")
        client = imswitchclient.connect()                      # $IMSWITCH_API_URL, else localhost

    The address as given is tried first, then the usual places (port 80 behind Docker
    on a Raspberry Pi, 8001 for ImSwitch started on a computer, http and https).
    Raises `ImSwitchConnectionError` listing what each address answered. Other
    keyword arguments go to `ImSwitchClient` (e.g. `socket_port`).
    """
    url = url or os.environ.get("IMSWITCH_API_URL") or "localhost"
    candidates = _candidates(url)
    first = candidates[0]
    ok, result = _probe(first, timeout)
    if ok:
        return ImSwitchClient(first, _openapi=result, **kwargs)
    kind, reason = result
    found, spec, tried = (None, None, []) if kind in ("timeout", "dns") else _find(candidates[1:])
    tried = [(first, reason)] + tried
    if found:
        logging.info(f"ImSwitch answers at {found} ({first}: {reason})")
        return ImSwitchClient(found, _openapi=spec, **kwargs)
    lines = "\n".join(f"  {uri}: {why}" for uri, why in tried)
    raise ImSwitchConnectionError(f"No ImSwitch found for {url!r}. Tried:\n{lines}\n{_ADDRESS_HELP}",
                                  url=url, tried=tried)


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
    def __init__(self, host=None, isHttps=None, port=None, route=None, socket_port=None,
                 _openapi=None):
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

        This connects to exactly the address given. `imswitchclient.connect(url)`
        also finds the port and path, and is the easier start. If nothing answers,
        `ImSwitchConnectionError` says why, and where ImSwitch does answer if it is
        on another port of the same host.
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
        self._openapi = _openapi if _openapi is not None else self._check_server()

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

        # Socket.IO (image updates) is opened on first use of `socketClient`
        self._socket_port = socket_port
        self._socket = None
        self._socket_error = None

    # -- Socket.IO --------------------------------------------------------------
    @property
    def socketClient(self):
        """Socket.IO connection for image updates, opened on first use; None if it
        could not connect (`connectSocket()` tries again). Keeps the last 100 image
        messages in `.images`."""
        if self._socket is None and self._socket_error is None:
            self.connectSocket()
        return self._socket

    @socketClient.setter
    def socketClient(self, value):
        self._socket, self._socket_error = value, None

    def connectSocket(self):
        """Open (again) the Socket.IO connection; returns it, or None if it failed."""
        try:
            self._socket = socketClient(host=self.host, port=self._socket_port or self.port,
                                        isHttps=self.isHttps)
            self._socket_error = None
        except Exception as e:
            logging.warning(f"Socket.IO connection to {self.host} failed: {e}")
            self._socket, self._socket_error = None, e
        return self._socket

    def close(self):
        """Close the connections to the server (HTTP session, Socket.IO, video stream)."""
        if self._socket is not None:
            try:
                self._socket.disconnect()
            except Exception:
                pass
            self._socket = None
        try:
            self.recordingManager.stopVideoStream()
        except Exception:
            pass
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _check_server(self):
        """The server's OpenAPI description; ImSwitchConnectionError if ImSwitch does not answer."""
        try:
            spec = self.get_json(self.base_swagger_uri)
        except ImSwitchConnectionError:
            raise
        except (requests.RequestException, ValueError) as e:
            kind, reason = _why(e)
            spec, error = None, (kind, reason)
        else:
            if spec is None or (isinstance(spec, dict) and "paths" in spec):
                return spec
            error = ("not_imswitch", "something answers, but ImSwitch's API is not at this path")
        kind, reason = error
        found = None
        if kind not in ("timeout", "dns"):
            others = [c for c in _candidates(_base(self.isHttps, self.host, self.port, self.route))
                      if c != self.base_uri]
            found, _, _ = _find(others)
        message = f"Cannot reach ImSwitch at {self.base_uri}: {reason}."
        message += (f"\nImSwitch answers at {found}: connect with that address, or use "
                    f"imswitchclient.connect({self.host!r}), which finds it."
                    if found else f"\n{_ADDRESS_HELP}")
        raise ImSwitchConnectionError(message, url=self.base_uri,
                                      tried=[(self.base_uri, reason)], found=found) from None

    def __repr__(self):
        return f"<ImSwitchClient {self.base_uri}>"

    def summary(self):
        """What this microscope has and is doing: cameras with exposure and gain, light
        sources, stage positions, objective, live view, running jobs and macros.
        Prints as a short overview; it is also a dict of what was read."""
        return summarize(self)

    @property
    def api(self):
        """Every function of this ImSwitch, built from the API description it serves:
        ``client.api.PositionerController.movePositioner(axis="X", dist=100)``.
        Print `client.api` for the controllers, `client.api.search("text")` to find a
        function, `help(...)` on one for its documentation."""
        if getattr(self, "_api", None) is None:
            if not getattr(self, "_openapi", None):
                self._openapi = self.get_json(self.base_swagger_uri)
            self._api = Api(self, self._openapi)
        return self._api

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
            stem = {c.replace("Controller", ""): c for c in index}
            close = [stem[c] for c in difflib.get_close_matches(
                controller.replace("Controller", ""), list(stem), n=3, cutoff=0.7)]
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




class _CallableModule(types.ModuleType):
    """`from imswitchclient import ImSwitchClient` gives this module, not the class (the
    package keeps the module under that name for `import imswitchclient.ImSwitchClient as
    imc`). Calling it creates a client, as calling the class does."""

    def __call__(self, *args, **kwargs):
        return ImSwitchClient(*args, **kwargs)


sys.modules[__name__].__class__ = _CallableModule
