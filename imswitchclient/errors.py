"""Exceptions that say what went wrong in words.

`ImSwitchError` carries the server's reason for a refused call (FastAPI's `detail`,
or the validation errors of the arguments), and `ImSwitchConnectionError` says why
nothing answered at an address and where ImSwitch does answer, if it found it.
Both subclass the `requests` exceptions the client raised before, so existing
`except requests.HTTPError` / `except requests.ConnectionError` blocks still work.
"""

import json

import requests


class ImSwitchError(requests.HTTPError):
    """ImSwitch answered a call with an error.

    Attributes: `status` (HTTP status code), `detail` (the server's reason, None if
    it gave none), `endpoint` (e.g. ``"LaserController/setLaserValue"``) and
    `response` (the `requests.Response`, None for errors found by the client).
    """

    def __init__(self, message, status=None, detail=None, endpoint=None, response=None):
        super().__init__(message, response=response)
        self.status = status
        self.detail = detail
        self.endpoint = endpoint


class ImSwitchConnectionError(requests.exceptions.ConnectionError):
    """Nothing answers at the address, or what answers is not ImSwitch.

    Attributes: `url` (the address asked for), `tried` (the addresses tried, with
    what each answered) and `found` (an address where ImSwitch does answer, or None).
    """

    def __init__(self, message, url=None, tried=(), found=None):
        super().__init__(message)
        self.url = url
        self.tried = list(tried)
        self.found = found


_GENERIC = ("Internal Server Error", "Not Found", "Method Not Allowed")


def server_detail(response):
    """The reason the server gave in an error response, as text; None if it gave none."""
    if response is None:
        return None
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and "detail" in body:
        detail = body["detail"]
        if isinstance(detail, list):        # FastAPI: invalid arguments
            parts = []
            for item in detail:
                if not isinstance(item, dict):
                    parts.append(str(item))
                    continue
                loc = [str(x) for x in item.get("loc", []) if x not in ("query", "body", "path")]
                parts.append(f"{'.'.join(loc) or 'request'}: {item.get('msg', item)}")
            return "; ".join(parts) or json.dumps(detail)
        if detail in _GENERIC:              # FastAPI's text for an unknown path
            return None
        return detail if isinstance(detail, str) else json.dumps(detail)
    if isinstance(body, dict) and isinstance(body.get("error"), str):
        return body["error"]
    text = (response.text or "").strip()
    if not text or text in _GENERIC:
        return None
    return text if len(text) <= 500 else text[:500] + " ..."


def error_from_response(response, endpoint, hint=None):
    """ImSwitchError for an HTTP error response, with the server's reason in the message."""
    detail = server_detail(response)
    status = response.status_code
    message = f"{endpoint}: HTTP {status} {response.reason or ''}".rstrip()
    if detail:
        message += f": {detail}"
    elif status >= 500:
        message += " (the server gave no reason; ImSwitch's log has the details)"
    if hint:
        message += f"\n{hint}"
    return ImSwitchError(message, status=status, detail=detail, endpoint=endpoint,
                         response=response)
