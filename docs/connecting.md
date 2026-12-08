# Connecting

## The address

Use the address you open ImSwitch with in the browser:

| Where ImSwitch runs | Browser address | In Python |
| --- | --- | --- |
| A Raspberry Pi / openUC2 FRAME (Docker) | `http://192.168.1.42` | `imswitchclient.connect("192.168.1.42")` |
| Your own computer, started with `imswitch` | `https://localhost:8001` | `imswitchclient.connect("localhost")` |
| Behind a domain with https | `https://scope.example.org` | `imswitchclient.connect("https://scope.example.org")` |

`connect` tries the address as given first, then the usual places on that host: port 80
(Docker on a Raspberry Pi), port 8001 over http and https (ImSwitch started on a
computer) and 443. It returns a client for the first address where ImSwitch answers:

```py
import imswitchclient

client = imswitchclient.connect("192.168.1.42")
print(client)          # <ImSwitchClient http://192.168.1.42:80/imswitch/api>
```

Copying the whole browser address works too, including a link to the API page
(`http://192.168.1.42/imswitch/api/docs`).

### Without an address

`imswitchclient.connect()` uses the environment variable `IMSWITCH_API_URL`, and
`localhost` if it is not set. ImSwitch sets `IMSWITCH_API_URL` for the notebooks it
serves itself (the Jupyter button in the ImSwitch web app), so there you need no address
at all:

```python
client = imswitchclient.connect()
```

### Exactly this address

`ImSwitchClient(url)` connects to the address given and nothing else; useful when
several ImSwitch instances run on one host. The older form with separate arguments
still works:

```py
import imswitchclient.ImSwitchClient as imc

client = imc.ImSwitchClient("http://192.168.1.42/imswitch/api")
client = imc.ImSwitchClient(host="192.168.1.42", port=80, isHttps=False)
```

A bare host name given to `ImSwitchClient` means port 8001 over http, as it always did;
`connect` is the one that searches.

## When it does not connect

Both raise `ImSwitchConnectionError`, which says what each address answered and, when
ImSwitch answers on another port of the same host, where:

```text
ImSwitchConnectionError: Cannot reach ImSwitch at http://localhost:8001/imswitch/api:
connection refused: nothing listens on this port.
ImSwitch answers at http://localhost:80/imswitch/api: connect with that address, or use
imswitchclient.connect('localhost'), which finds it.
```

| The error says | Likely cause |
| --- | --- |
| no answer within 5 s | The microscope is off, or your computer is not in its network or VPN. |
| the host name is not known | A typo, or a name that only resolves in another network: use the IP. |
| connection refused | ImSwitch is not running, or runs on another port. |
| ImSwitch's API is not at this path | Something else answers there, or the path is not `/imswitch/api`. |
| the https handshake failed | The server speaks plain http: use `http://`. |
| the server closed the connection | The server expects https: use `https://`. |

## https and certificates

ImSwitch started on a computer serves https with a self-signed certificate. The client
does not check certificates, so this needs nothing from you; the warning `urllib3` would
print on every call is silenced for the microscope's host only.

## Remote access

The client only needs to reach the microscope's address over the network. Over a VPN
such as Tailscale, use the microscope's VPN address (`imswitchclient.connect("100.x.y.z")`).
Calls then take longer; functions with long waits (`snapAndWait`, `waitForRun`) poll the
server, so they are not affected by a slow connection.

## Closing

A client holds an HTTP session and, once used, a Socket.IO connection. In scripts, close
it when done, or use `with`:

```py
with imswitchclient.connect("192.168.1.42") as client:
    client.summary()
```

## A simulated microscope

ImSwitch ships a simulated microscope: virtual camera, stage, lasers and objective, no
hardware. Start ImSwitch with its setup file and connect to it like to a real one:

```bash
imswitch --headless --no-ssl --config-file example_virtual_microscope.json
```

```py
client = imswitchclient.connect("localhost:8001")
```

All examples in these pages are tested against it.
