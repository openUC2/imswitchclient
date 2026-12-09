# Light sources

In ImSwitch, lasers, LEDs and anything else driven by a laser or PWM channel of the
electronics (a shutter, a pump, a valve) are *lasers*: a name, a value and on/off.

```py
import imswitchclient
client = imswitchclient.connect("192.168.1.42")
```

```python
lasers = client.lasersManager
lasers.getLaserNames()
```

## Value and on/off

```python
name = lasers.getLaserNames()[-1]
lasers.getLaserValueRanges(name)          # (min, max) the value may take, e.g. (0, 1023)
lasers.setLaserOn(name, 200)              # set the value and switch on
lasers.getLaserActive(name), lasers.getLaserValue(name)
lasers.setLaserOff(name)                  # value 0 and off
```

`setLaserValue(name, value)` and `setLaserActive(name, True)` do the two steps
separately. The value is in the unit of the device: PWM counts for UC2 boards, mW for
some lasers.

## For a fixed time

`runLaserFor` switches a channel on, waits, and switches it off, also when the cell is
interrupted or a call fails, so a pump or a light is never left running:

```python
lasers.runLaserFor(name, 200, duration=0.5)                  # 0.5 s at value 200
```

`on_tick=print` reports the elapsed time, and a `threading.Event` as `stop_event` ends
the run early from another thread.

## LED matrix

Microscopes with an LED matrix (e.g. for DPC or darkfield) have patterns:

```py
leds = client.ledMatrixManager
leds.setAllLED(state=1, intensity=128)                       # all on
leds.setRing(ring_radius=3, intensity=255)                   # darkfield ring
leds.setHalves(intensity=255, direction="left")              # DPC half
leds.setAllLEDOff()
```

`client.api.LEDMatrixController` lists every pattern the connected matrix offers.

## Light in a macro

A shutter or filter turret that needs a sequence of channel pulses is best saved as a
[macro](jobs-and-macros.md#macros) in ImSwitch; then one call moves it, from the web app,
from Python, or from another program.
