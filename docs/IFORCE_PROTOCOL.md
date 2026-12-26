# WingMan Formula Force: architecture and I-Force protocol

[Deutsche Version](IFORCE_PROTOCOL_DE.md) · Updated 2026-12-26

Technical reference for the Logitech WingMan Formula Force (E-UA2, USB ID `046D:C291`) and `wingman_driver_plus.py`. Not the Formula Force GP.

The wheel uses I-Force rather than a USB HID PID interface directly usable by modern Windows games. The Python bridge connects its native USB packets to a virtual vJoy device.

## Architecture

```mermaid
flowchart TD
    G["Game / DirectInput"] <-->|"Axes, buttons / FFB effects"| V["vJoy device 1"]
    V <-->|"vJoy reports / input values"| P["wingman_driver_plus.py"]
    P <-->|"USB via PyUSB + libusb"| W["WinUSB"]
    W <-->|"I-Force: input, status / commands"| L["WingMan Formula Force"]
    Z["Zadig: one-time setup"] -.-> W
```

| Component | Purpose | When required |
| --- | --- | --- |
| Zadig | Assign WinUSB to this USB device | Once during setup |
| WinUSB | Expose the USB interface to PyUSB/libusb | Loaded when the device is connected |
| Python | Scale inputs, manage FFB effects and translate them into I-Force | While playing |
| vJoy | Virtual wheel and FFB callback interface | Configure device 1 with X/Y/Z, six buttons and the desired effects |

Close either driver before using the monitor or hardware tests. Do not access the USB device concurrently. The extended driver requires `pyvjoyffb==0.4`, `pyusb` and `libusb-package`.

**Evidence.** The packet layouts follow the Python and Linux I-Force drivers. The original observations from 2026-12-22 are supplemented by [Tests 1–13](test-results/2026-12-24_E-UA2.md) and [Tests 14–20](test-results/2026-12-24_E-UA2-followup.md) on 2026-12-24. The reports distinguish console output, received USB payloads and subjective impressions. Offline tests alone cannot establish hardware behavior.

Codes and addresses below are hexadecimal unless stated otherwise. Multibyte values use little-endian order: `10 27` is `0x2710` = 10000 decimal. Byte offsets are zero-based and include the packet ID.

## What the wheel sends

Steering, pedals and buttons are combined in one input packet (ID `03`), not separate commands for each action.

### Input packet 03

| Byte | Field | Values |
| --- | --- | --- |
| 0 | Packet ID | `03` |
| 1–2 | Signed steering | Approximately −2048 (left) to 0 (centre) to +2047 (right) |
| 3 | Accelerator | `ff` released, `00` fully pressed |
| 4 | Brake | `ff` released, `00` fully pressed |
| 5 | Ignored by Python driver | Meaning not established |
| 6 | Buttons | One bit per button; see below |
| 7 | Linux I-Force layout: high nibble = hat direction; low nibble may carry secondary hat/button information | `f0` reportedly observed; ignored by Python driver |

Examples constructed from the packet layout (`..` = unresolved byte 5):

| Action | Changed field | Example packet |
| --- | --- | --- |
| Neutral position | No buttons, pedals released | `03 00 00 ff ff .. 00 f0` |
| Full left | Bytes 1–2 = `00 f8` | `03 00 f8 ff ff .. 00 f0` |
| Full right | Bytes 1–2 = `ff 07` | `03 ff 07 ff ff .. 00 f0` |
| Full throttle | Byte 3 = `00` | `03 00 00 00 ff .. 00 f0` |
| Full brake | Byte 4 = `00` | `03 00 00 ff 00 .. 00 f0` |
| Left paddle | Byte 6 = `01` | `03 00 00 ff ff .. 01 f0` |
| Right paddle | Byte 6 = `02` | `03 00 00 ff ff .. 02 f0` |
| Upper left button | Byte 6 = `04` | `03 00 00 ff ff .. 04 f0` |
| Upper right button | Byte 6 = `08` | `03 00 00 ff ff .. 08 f0` |
| Lower left button | Byte 6 = `10` | `03 00 00 ff ff .. 10 f0` |
| Lower right button | Byte 6 = `20` | `03 00 00 ff ff .. 20 f0` |

Simultaneous button presses combine with bitwise OR, e.g. left paddle and upper left button = `05`.

### Status packet 02

The driver receives these messages but does not use them to control FFB. According to the Linux driver's interpretation (raw USB packet with ID included):

| Byte | Meaning |
| --- | --- |
| 0 | `02`, status |
| 1 | Status flags; Linux maps bit 1 to `BTN_DEAD`. Not a verified counter. |
| 2 | Bit 7 = effect playing, bits 0–6 = effect number |
| 3 | Not further interpreted here |
| 4 onward | Optional addresses of updated effect modifiers, two bytes per address, little-endian |

For example, `02 07 80` means slot 0 playing and `02 07 00` means slot 0 stopped **under the Linux interpretation**. The [2026-12-24 follow-up](test-results/2026-12-24_E-UA2-followup.md#test-20-incoming-status--eingehender-status) observed slots 0–9 cyclically, about 50 reports/s overall and one report per slot about every 200 ms. For slot 1 all 4 before and 4 after samples reported stopped, and all 10 during samples reported playing. The fourth byte `e6` persisted after STOP; flags changed from `03` to `07` before START, with their exact meaning still unverified. Status does not constitute a guaranteed acknowledgement of every output command.

The corrected monitor no longer masks any status byte: changes in the third byte remain visible. Exact duplicates are suppressed by default; `--all` disables the filter.

### Startup queries

The driver queries the wheel via USB control transfers (request type `c1`, request = ASCII letter, value/index = 0, up to 16 reply bytes). These meanings and reported device values are based on I-Force and prior project observations; the Python driver does not validate them or dynamically allocate memory based on the responses.

| Query | Meaning / reported value |
| --- | --- |
| `O` | Device ready |
| `M` | Manufacturer 046D (Logitech) |
| `P` | Product C291 |
| `B` | 200 bytes of effect memory |
| `N` | 10 effect slots |

## vJoy input mapping

Steering and pedals are scaled linearly into 1–32768; there is no progressive steering curve.

| Wheel input | vJoy | Values (decimal unless noted) |
| --- | --- | --- |
| Steering | X | Left 1, centre 16389, right 32768 |
| Accelerator | Y | Released 1, fully pressed 32768 |
| Brake | Z | Released 1, fully pressed 32768 |
| Left paddle | Button 1 | Bit `01` |
| Right paddle | Button 2 | Bit `02` |
| Upper left | Button 3 | Bit `04` |
| Upper right | Button 4 | Bit `08` |
| Lower left | Button 5 | Bit `10` |
| Lower right | Button 6 | Bit `20` |

With `PEDAL_MODE = "combined"`, accelerator and brake share Y; Z stays at the midpoint.

## Output commands to the wheel

Each USB OUT command starts with a command byte. Commands `40`–`43` control centring, playback, enable state and gain. Commands `01`–`05` upload effect definitions and modifiers; `41` starts or stops an effect.

### Immediate control commands

| Command | Meaning |
| --- | --- |
| `42 04` | Enable FFB; the driver configures centring separately |
| `42 01` | Disable FFB |
| `43 00` to `43 7f` | Overall hardware gain, 0–100% |
| `40 04 01` | Centring spring control, before and after setting the level |
| `40 03 00` to `40 03 7f` | Centring strength; zero = off |
| `41 nn 01 01` | Play effect in slot `nn` once |
| `41 nn 00 00` | Stop effect in slot `nn` |

### Uploaded effect data

| Code | Purpose | Fields in transmission order |
| --- | --- | --- |
| `03` | Constant magnitude | Address (2 bytes), magnitude |
| `02` | Envelope | Address (2), attack time (2), initial level, fade time (2), final level |
| `04` | Periodic modifier | Address (2), magnitude, offset, phase, period in ms (2) |
| `05` | Spring/damper condition | Address (2), right coefficient, left coefficient, centre (2), deadband (2), right saturation, left saturation |
| `01` | Core effect | Slot, type, axes/trigger button, duration in ms (2), direction, trigger repeat interval (2), modifier 1 address (2), modifier 2 address (2), start delay (2) |

### Effect type (byte 2 of command 01)

| Code | Effect | Reported real-wheel confirmation |
| --- | --- | --- |
| `00` | Constant force | Yes |
| `20` | Square wave | Yes |
| `21` | Triangle wave | Tactile response |
| `22` | Sine wave | Yes |
| `23` | Sawtooth up | Tactile response |
| `24` | Sawtooth down | Tactile response |
| `40` | Spring | Yes |
| `41` | Damper | Yes |

### Direction for constant force

| Code | Meaning |
| --- | --- |
| `40` | Push left |
| `c0` | Push right |
| `00`, `80` | No X force expected; not used by the driver for constant force |

### Device memory layout

The driver uses six of the reportedly available ten effect slots (200 bytes of effect memory). Modifier addresses are fixed; the three vibration slots are assigned dynamically to active vJoy blocks.

| Slot | Purpose | Modifier 1 | Modifier 2 |
| --- | --- | --- | --- |
| 0 | Constant force | `0000` magnitude | `0002` envelope |
| 1 | Vibration 1 | `0010` periodic | `001c` envelope |
| 2 | Vibration 2 | `002a` periodic | `0036` envelope |
| 3 | Vibration 3 | `0044` periodic | `0050` envelope |
| 4 | Spring | `005e` X condition | `0066` unused second axis |
| 5 | Damper | `006e` X condition | `0076` unused second axis |

Linux modifier allocation sizes: magnitude 2, periodic 12, envelope 14, condition 8 bytes. Used memory addresses span `0x00–0x7d`.

### E-UA2 observations

- In the reported E-UA2 tests, the envelope (`02`) determined the felt constant force; the driver's magnitude block (`03`) stays at 127. This is not a general claim about all I-Force devices.
- Below approximately 30–35 (decimal), the tested push was weak or imperceptible. These are not calibrated force values.
- The hardware duration `ff ff` reportedly did not work; the driver uploads 10 seconds and refreshes ongoing effects about every 5 seconds.
- A running vibration reportedly adopts new parameters only after another playback command.

## Worked command sequences

Vibration, spring and push examples are based on the reported 2026-12-22 hardware tests and the code, not original USB captures. Start and shutdown sequences are code-derived. Use low forces when testing hardware, keep clear of the end stops, and disconnect wheel power if forces remain unexpectedly.

### Slow vibration (5 Hz)

| Command | Meaning |
| --- | --- |
| `04 10 00 2d 00 00 c8 00` | Periodic modifier at 0010: level 45, offset 0, phase 0, period 200 ms |
| `02 1c 00 00 00 2d 00 00 2d` | Envelope at 001c: initial/final level 45 |
| `01 01 22 20 10 27 40 00 00 10 00 1c 00 00 00` | Slot 1, sine, 10 s, left direction, modifiers 0010/001c |
| `41 01 01 01` | Start slot 1 |
| `41 01 00 00` | Stop slot 1 |

A period of `28 00` (40 ms) gives 25 Hz instead.

### Constant push left

| Command | Meaning |
| --- | --- |
| `03 00 00 7f` | Magnitude at 0000, full |
| `02 02 00 00 00 3c 00 00 3c` | Envelope at 0002, level 60 |
| `01 00 00 20 10 27 40 00 00 00 00 02 00 00 00` | Slot 0, constant force, 10 s, left |
| `41 00 01 01` | Start slot 0 |
| `41 00 00 00` | Stop slot 0 |

For a push right, use direction `c0` instead of `40` in the core effect.

### Medium spring

| Command | Meaning |
| --- | --- |
| `05 5e 00 3c 3c 00 00 00 00 3c 3c` | X condition: coefficients 60, centre 0, deadband 0, saturations 60 |
| `05 66 00 00 00 00 00 00 00 00 00` | Unused second axis |
| `01 04 40 c0 10 27 00 00 00 5e 00 66 00 00 00` | Slot 4, spring, 10 s |
| `41 04 01 01` | Start slot 4 |
| `41 04 00 00` | Stop slot 4 |

The damper uses slot 5, type `41`, addresses 006e/0076; stop with `41 05 00 00`.

### Driver startup

After successful vJoy FFB callback registration:

1. `42 04` enables FFB.
2. `43 7f` sets hardware gain to 100%.
3. `40 04 01`, `40 03 00`, `40 04 01` set centring to zero.
4. The worker sets centring to 30 (`CENTRING_STRENGTH`) using `40 04 01`, `40 03 1e`, `40 04 01` when actuators are active.
5. The worker starts base damping of 35 (`BASE_DAMPER`) when active, e.g. using `05 6e 00 23 23 00 00 00 00 23 23` and the remaining core/playback commands.

### Driver shutdown

1. `42 01`: disable FFB.
2. `41 00 00 00` through `41 05 00 00`: stop all six slots.
3. `40 04 01`, `40 03 00`, `40 04 01`: set centring to zero.
4. `42 01`: disable FFB again.

Each shutdown operation is attempted even if another fails.

## Game effects to I-Force

vJoy reports and I-Force commands are separate namespaces. Reports update logical effect state; the worker translates the resulting forces rather than forwarding individual reports directly.

| vJoy report | Content | Driver behavior |
| --- | --- | --- |
| `01` | Effect type, duration, gain, direction | Store effect parameters |
| `03` | Spring and damper parameters | Condition modifier `05` |
| `04` | Periodic parameters | Modifiers `04` and `02` |
| `05` | Constant force, −10000 to +10000 | Envelope `02`, plus `03` and `01` for new push/direction change |
| `0a` | 1 start, 2 solo start, 3 stop | Change effect state; worker starts/stops as needed via `41` |
| `0b` | Free effect block | Remove block and recompute remaining forces |
| `0c` | Device control | Change device/effect state |
| `0d` | Device gain, 0–255 | Scale game effects in software; hardware gain remains full |

### Device control (vJoy report 0c)

| Value | Meaning |
| --- | --- |
| 1 | Enable actuators |
| 2 | Disable actuators |
| 3 | Stop all game effects; base damper and centring may remain active |
| 4 | Reset: clear effects, unpause, enable actuators |
| 5 | Pause |
| 6 | Continue |

Disable, pause or zero device gain also stops centring and base damping (not necessarily physical power). At nonzero gain, the game effects are scaled by that gain, but built-in centring and base damping are not scaled proportionally.

### Effect type mapping

| Effect | vJoy type (decimal) | I-Force code |
| --- | --- | --- |
| Constant | 1 | `00` |
| Square | 3 | `20` |
| Sine | 4 | `22` |
| Triangle | 5 | `21` |
| Sawtooth up | 6 | `23` |
| Sawtooth down | 7 | `24` |
| Spring | 8 | `40` |
| Damper | 9 | `41` |

Ramp, inertia, friction and game-defined envelopes are not passed through.

### Strength conversion

With default settings, full effect and device gain, full X direction and one game effect. Spring values assume symmetric coefficients and adequate saturation. These are protocol values, not measured torque.

| Game force | Constant | Vibration | Spring |
| --- | --- | --- | --- |
| 25% | 47 (`2f`) | 33 (`21`) | 12 (`0c`) |
| 50% | 74 (`4a`) | 47 (`2f`) | 25 (`19`) |
| 100% | 127 (`7f`) | 74 (`4a`) | 50 (`32`) |

The extended driver ignores constant forces below 2% and uses `FFB_MIN_LEVEL=20` above the deadband. With `BASE_DAMPER=35`, each side must reach 35 in both coefficient and saturation to retain its game values. If only one side qualifies, it can be combined with base damping only when centre and deadband are zero. Otherwise the driver uses base damping alone. If both sides qualify, the game’s centre and deadband apply. See [update timing and LFS results](EXPERIMENTAL_CONDITION_UPDATES.md).

## Effect lifecycle and timing

- Input: USB read timeout is 100 ms. Valid type-03 packets of at least seven bytes update vJoy immediately. Input rate has not been measured.
- The vJoy callback records game effect parameters and state under a lock. During operation the worker is the sole USB OUT writer; the main thread receives USB input.
- Constant force: sum signed, X-projected, effect-gain-scaled contributions, apply device gain and clamp to −1…+1. One shared hardware effect, not one slot per game effect.
- Periodic effects: retain at most the three strongest by calculated level; map active vJoy IDs onto hardware slots 1–3. Larger parameter changes wait at least 100 ms and smaller changes 250 ms; normal checks happen at most roughly every 50 ms. Parameter changes try to preserve approximate phase continuity unless a new phase was explicitly requested.
- Spring/damper: one hardware slot each. Select the strongest active condition per type by the sum of absolute X coefficients; use signed coefficients, centre, deadband and saturations. Base damping can replace the selected game damper.
- Duration: by default logical effect duration × LoopCount limits playback. Durations 0, 0x7fff and 0xffff, and LoopCount ≥ 255, are treated as indefinite. Pause freezes logical elapsed time. Expiry is final until an explicit START, even if duration is subsequently changed. START/SOLO START resets the logical timer and assigns a unique start generation, including after FREE/RESET; an existing periodic effect is stopped and restarted with its requested phase when needed.
- Hardware duration is independently set to 10 seconds; refresh an ongoing effect about every 5 seconds. This is not a game-effect time limit.
- The worker waits for state changes or a 50 ms timeout, then adds a 20 ms wait between iterations. This limits constant-force updates to at most approximately 50/s, and additional effect checks to around 20/s. USB latency, throttling and OS scheduling can reduce the rate. No real-time guarantee.
- Consecutive USB output failures are retried up to a total of five failed attempts; uncertain effects are re-uploaded or stopped. On repeated failure the FFB worker stops and attempts all shutdown commands; steering/pedals continue if USB input is still working. Five consecutive USB read errors end the driver. Unexpected programming errors are not retried as USB failures.
- Explicit START is the default. The opt-in `ALLOW_MIDGAME_RESUME` can recover constant forces after restarting the script during a game, without the game's START report.

## Diagnostics and tests

From the `Logitech_formula_force_driver` directory:

```powershell
py wingman_monitor.py
py wingman_monitor.py --all
py wingman_driver_plus.py test
py -m unittest -v test_wingman_driver_plus test_wingman_monitor
```

Do not run the monitor/hardware test alongside the driver. The monitor sends no I-Force FFB commands but sets the USB configuration. It displays changed bytes and a status decode explicitly labelled as Linux interpretation. `--all` also prints duplicates. While the driver runs, `DEBUG_FFB = True` prints outgoing commands and changed incoming status packets, for diagnostics only, not as acknowledgements or feedback control. Debug printing may affect timing.

The 64 offline tests (37 previously passed on Windows; expanded suite passed locally with mocks) exercise effect lifecycle, gain, pause, expiry, restart, error handling and status filtering without physical USB devices. The hardware test can move the wheel. There is deliberately no closed-loop control based on status packets; the follow-up START/STOP observations support diagnostic decoding only, not a closed feedback loop or guaranteed acknowledgements.

## Open issues

- Triangle and both sawtooth codes produced tactile responses in tests 14–16; no instrumented waveform verification.
- Input byte 5, the precise meaning of all status flags and addresses, and general reliability of playback status beyond the demonstrated slot-1 test remain open.
- Spring parameter-only, stop/play and full-upload updates were compared in tests 17–19. The parameter-only change increased resistance but had a brief reported gap. A gap-free update has not been established. See the [follow-up report](test-results/2026-12-24_E-UA2-followup.md).
- Codes target USB ID 046D:C291; other wheels have not been tested.
- Ramp, inertia, friction, game-defined envelopes and start delays are not supported; this is not complete DirectInput FFB emulation.
- Actual update rate, torque and hardware timing have not been measured.

## Test record

- [2026-12-24 E-UA2 verification report (EN/DE)](test-results/2026-12-24_E-UA2.md): Windows regression results, hardware observations, reference game Live for Speed, and captured vJoy log.

## Sources

- [Extended driver](../Logitech_formula_force_driver/wingman_driver_plus.py), [tests](../Logitech_formula_force_driver/test_wingman_driver_plus.py) and [monitor](../Logitech_formula_force_driver/wingman_monitor.py).
- [Original project by PhilColbert](https://github.com/PhilColbert/Logitech_formula_force_driver).
- E-UA2 hardware reports, 2026-12-24, [Tests 1–13](test-results/2026-12-24_E-UA2.md) and [Tests 14–20](test-results/2026-12-24_E-UA2-followup.md).
- [Linux iforce-ff.c](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/iforce/iforce-ff.c), [iforce-packets.c](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/iforce/iforce-packets.c) and [iforce.h](https://github.com/torvalds/linux/blob/master/drivers/input/joystick/iforce/iforce.h), Vojtech Pavlik / Johann Deneux and other contributors: protocol layouts and effects. Linux source GPL-2.0-or-later.
- [vJoy (BrunnerInnovation)](https://github.com/BrunnerInnovation/vJoy) and [pyvjoyffb](https://pypi.org/project/pyvjoyffb/) 0.4: vJoy reports and interface.
