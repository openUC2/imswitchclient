"""Python client for the ImSwitch REST API.

    import imswitchclient
    client = imswitchclient.connect("http://192.168.1.42")   # the address of ImSwitch in the browser
"""
# Keep `imswitchclient.ImSwitchClient` the module: notebooks import it as
# `import imswitchclient.ImSwitchClient as imc` and call `imc.ImSwitchClient(...)`.
from .ImSwitchClient import connect, parseBaseUrl  # noqa: F401
from .errors import ImSwitchConnectionError, ImSwitchError  # noqa: F401

__author__ = """Benedict Diederich"""
__email__ = 'benedictdied@gmail.com'
__version__ = '0.3.0'
