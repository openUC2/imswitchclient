#!/usr/bin/env python
"""The documentation's examples, and the managers' endpoints, against a running ImSwitch.

Runs only when `IMSWITCH_TEST_URL` names a server, which should be a simulated one
(ImSwitch with `example_virtual_microscope.json`): the examples move the stage, switch
light and save a macro. The CI workflow starts one in Docker.

    IMSWITCH_TEST_URL=http://localhost:8001 pytest tests/test_docs.py

Every ```python block of a page runs, in order, in one namespace per page that starts
with `imswitchclient` and a connected `client`; ```py blocks are for reading only.
"""

import glob
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import imswitchclient  # noqa: E402

URL = os.environ.get("IMSWITCH_TEST_URL")
ROOT = os.path.join(os.path.dirname(__file__), "..")
PAGES = sorted(glob.glob(os.path.join(ROOT, "docs", "**", "*.md"), recursive=True))
BLOCK = re.compile(r"^```python\n(.*?)^```", re.S | re.M)

# Endpoints the managers still wrap although current servers removed them; they fail
# with a 404 that says so, and their documentation says it too.
REMOVED = {"HistoScanController", "RecordingController/video_feeder",
           "CommunicationChannel/get_image"}

pytestmark = pytest.mark.skipif(not URL, reason="set IMSWITCH_TEST_URL to a (simulated) ImSwitch")


@pytest.fixture(scope="module")
def client():
    with imswitchclient.connect(URL) as c:
        yield c


@pytest.mark.parametrize("page", PAGES, ids=lambda p: os.path.relpath(p, os.path.join(ROOT, "docs")))
def test_examples_run(page, client):
    blocks = BLOCK.findall(open(page, encoding="utf-8").read())
    namespace = {"imswitchclient": imswitchclient, "client": client}
    for i, code in enumerate(blocks):
        try:
            exec(compile(code, f"{os.path.basename(page)} block {i + 1}", "exec"), namespace)
        except Exception as e:
            raise AssertionError(f"{os.path.basename(page)}, block {i + 1}:\n{code}\n"
                                 f"-> {type(e).__name__}: {e}") from e


def test_getting_started_notebook_runs(monkeypatch):
    nbformat = pytest.importorskip("nbformat")
    nbclient = pytest.importorskip("nbclient")
    monkeypatch.setenv("IMSWITCH_API_URL", URL)       # the notebook connects with None
    monkeypatch.setenv("PYTHONPATH", os.path.abspath(ROOT) + os.pathsep
                       + os.environ.get("PYTHONPATH", ""))
    notebook = nbformat.read(os.path.join(ROOT, "examples", "getting_started.ipynb"), as_version=4)
    nbclient.NotebookClient(notebook, timeout=180, kernel_name="python3").execute()


def test_managers_call_endpoints_the_server_has(client):
    """Each '<Controller>/<function>' in the managers' code exists on the server
    (if the server has that controller at all, as setups differ)."""
    have = imswitchclient.api.endpoints_by_controller(client._openapi)
    missing = set()
    for path in glob.glob(os.path.join(ROOT, "imswitchclient", "*.py")):
        source = open(path, encoding="utf-8").read()
        for controller, function in re.findall(
                r"([A-Za-z0-9]+Controller|CommunicationChannel)/([A-Za-z_][A-Za-z_0-9]*)", source):
            if controller in REMOVED or f"{controller}/{function}" in REMOVED:
                continue
            if controller in have and function not in have[controller]:
                missing.add(f"{os.path.basename(path)}: {controller}/{function}")
    assert not missing, "the managers call endpoints this server does not have:\n" + \
        "\n".join(sorted(missing))


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
