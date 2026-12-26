# Logitech WingMan Formula Force – Windows 10/11 driver (via vJoy)

> [Live for Speed results and limits / LFS-Ergebnisse und Grenzen](docs/EXPERIMENTAL_CONDITION_UPDATES.md). On one E-UA2, reducing `FFB_MIN_LEVEL` from 35 to 20 improved straight-line tracking. Dynamic spring/damper changes remain unverified in-game. / Mit 20 statt 35 hielt das getestete E-UA2 die Spur besser. Dynamische Feder- und Dämpferänderungen bleiben im Spiel zu prüfen.

Gets the original **Logitech WingMan Formula Force** USB wheel (USB ID `046D:C291`) working on 64-bit Windows 10/11 – steering, pedals, buttons **and force feedback** – where Logitech's old XP-era drivers no longer install.

It works as a small Python program that talks to the wheel directly over USB and presents it to games as a **vJoy** virtual wheel. Force-feedback commands that games send to vJoy are translated into the wheel's own I-Force protocol.

> Not the **Formula Force GP** – that is a different model (`046D:C293`) with a different protocol.

## Technical documentation / Technische Dokumentation

- [I-Force protocol and driver architecture (English)](docs/IFORCE_PROTOCOL.md)
- [I-Force-Protokoll und Treiberarchitektur (Deutsch)](docs/IFORCE_PROTOCOL_DE.md)
- [E-UA2 verification report / Testbericht 2026-12-24 (EN/DE), tests 1–13](docs/test-results/2026-12-24_E-UA2.md)
- [E-UA2 follow-up / Weitere Hardwaretests 14–20 (EN/DE)](docs/test-results/2026-12-24_E-UA2-followup.md)
- [Hardware test instructions / Hardwaretest-Anleitung (EN/DE)](docs/HARDWARE_VALIDATION.md)

With `DEBUG_FFB = True`, the extended driver logs outgoing commands and changed incoming status packets. The Linux-derived status interpretation is diagnostic only. / Im Debug-Modus protokolliert der erweiterte Treiber gesendete Befehle und geänderte Statuspakete.

## What works

| | |
|---|---|
| Steering | ✅ about −2048 … +2047, mapped to vJoy X |
| Accelerator / brake | ✅ separate axes (Y, Z) or combined on Y |
| Buttons | ✅ 4 wheel buttons + 2 paddles → vJoy buttons 1–6 |
| Centring spring | ✅ adjustable |
| Force feedback (both drivers) | ✅ Constant force |
| Spring / damper / sine / square (`wingman_driver_plus.py`) | ✅ Confirmed on real hardware |
| Triangle / sawtooth (`wingman_driver_plus.py`) | ✅ Tactile response confirmed; waveform not measured |

Reference game: **[Live for Speed (LFS)](https://www.lfs.net/)**, used for practical driving and force-feedback tests. On 2026-12-24 the Windows offline suite passed 37/37, all 13 hardware-menu tests produced a felt response, and the SDL/vJoy tester confirmed both constant-force directions. All seven follow-up tests (14–20) also ran on the E-UA2: triangle and both sawtooth codes produced tactile responses, spring updates were compared, and the reported playback bit matched START/STOP. See the [baseline](docs/test-results/2026-12-24_E-UA2.md) and [follow-up report](docs/test-results/2026-12-24_E-UA2-followup.md) for the observations and limitations.


## Requirements

- Windows 10 or 11 (64-bit)
- Python 3.8 or newer (from python.org or the Microsoft Store)
- The wheel's **power adapter plugged in** (needed for force feedback)

## Setup (once)

### 1. Give the wheel a USB driver with Zadig

1. Download **Zadig** from <https://zadig.akeo.ie>.
2. Plug the wheel in. **Options → List All Devices**.
3. Select **WingMan Formula Force** and check the USB ID shows **046D C291** (choosing the wrong device replaces *that* device's driver).
4. Choose **WinUSB** and click **Install Driver**.

To undo: Device Manager → right-click the wheel → *Uninstall device* → tick *delete the driver*.

### 2. Install vJoy

Install the **signed vJoy 2.2.x** from the BrunnerInnovation fork's Releases page: <https://github.com/BrunnerInnovation/vJoy> (run the installer as administrator, then restart). Older vJoy builds often don't load on Windows 11.

Open **Configure vJoy** and set up **device 1**:

- Axes: **X, Y, Z**
- Buttons: **6**
- POV hat switches: **0**
- **Enable Effects** ticked, with at least **Constant Force** ticked

Click **Apply**.

Example with vJoy 2.2.2.0, including the additional effects used by `wingman_driver_plus.py`:
*Beispiel mit vJoy 2.2.2.0, samt den zusätzlichen Effekten für `wingman_driver_plus.py`:*

![Configure vJoy 2.2.2.0, device 1: axes X, Y, Z, 6 buttons, 0 POVs, effects enabled except Ramp, Inertia and Friction](Logitech_formula_force_driver/images/vjoy_2.2.2.0_config.png)

### 3. Install the Python libraries

```
py -m pip install pyusb libusb-package pyvjoyffb==0.4
```

(`pyvjoyffb` is imported as `pyvjoy`.)

## Running

If you cloned the repository or extracted its ZIP, open PowerShell in the folder containing this README. The Python scripts are one level deeper. Run the first command once per new terminal opened here.

```powershell
Set-Location .\Logitech_formula_force_driver
py .\wingman_driver_plus.py
```

If you downloaded only `wingman_driver_plus.py`, open PowerShell in its folder and run just the second command.

Leave the window open while playing. **Ctrl+C** stops the driver. During shutdown the driver attempts to disable force feedback, stop its effects and set built-in centring to zero. If force persists after a USB error, disconnect the wheel’s power supply.

Start the driver **before** the game where possible. After a mid-game restart, the extended driver normally waits for the game to start the effect again.

To check it's working, run `joy.cpl` – a **vJoy Device** should move with the wheel, pedals and buttons.

## Settings

At the top of `wingman_driver.py`:

| Setting | Default | Meaning |
|---|---|---|
| `VJOY_DEVICE` | `1` | vJoy device number to feed |
| `PEDAL_MODE` | `"separate"` | `"separate"` = accelerator on Y, brake on Z; `"combined"` = both on Y (older games) |
| `CENTRING_STRENGTH` | `30` | wheel's own centring spring while running, 0–127 (0 = off) |
| `FFB_MIN_LEVEL` | `35` | weakest push the wheel can feel; game forces are scaled from here up to 127 |
| `FFB_DEADBAND` | `0.02` | game forces below 2% are treated as zero |
| `INVERT_FFB` | `False` | set `True` if forces push the wrong way |
| `LOG_FFB_EVENTS` | `300` | number of game FFB events written to `wingman_ffb_log.txt` (0 = none) |
| `DEBUG_FFB` | `True` | print every command sent to the wheel – set `False` once it works |

## Extended version: `wingman_driver_plus.py` (experimental)

*Eine deutsche Beschreibung steht im nächsten Abschnitt.*

Same as `wingman_driver.py`, plus vibration (sine, square, triangle, sawtooth), spring and damper effects from games. Effects with a fixed duration also end on their own.

> Confirmed on a real wheel with the guided test: sine and square vibration, spring, damper, vibration combined with a constant force, and changing the strength of a running vibration or spring (the wheel ignores new vibration values until the effect is restarted, so the driver restarts it). A first test in a game (vJoy 2.2.2.0) also worked. Triangle and both sawtooth variants also produced tactile responses in tests 14–16; exact waveforms were not measured. The spring update can cause a brief soft spot; the extended driver now limits update frequency.

1. For the optional guided test, close the game and any running driver, then run `py wingman_driver_plus.py test`. **The wheel can move on its own - hold it lightly.** Results are saved to `wingman_effekte_ergebnis.txt`. (Prompts are in German.)
2. In *Configure vJoy*, also tick the Sine, Square, Triangle, Sawtooth, Spring and Damper effects for device 1.
3. Run `py wingman_driver_plus.py` before starting the game.

Friction, inertia, ramp and game-defined envelopes are not supported.

This version needs exactly `pyvjoyffb` 0.4: `py -m pip install pyvjoyffb==0.4`. After repeated USB output errors it switches force feedback off; steering and pedals keep working as long as USB input remains available. If USB input fails repeatedly (e.g. the wheel is unplugged), the driver exits. Offline tests (no wheel needed): `py -m unittest -v test_wingman_driver_plus test_wingman_monitor` (64 offline tests passed locally; the earlier 37 also passed on Windows).

### Settings of the extended version

At the top of `wingman_driver_plus.py`. Save the file and restart the driver after a change.

| Setting | Default | Meaning |
|---|---|---|
| `VJOY_DEVICE` | `1` | vJoy device number to feed |
| `PEDAL_MODE` | `"separate"` | `"separate"` = accelerator on Y, brake on Z; `"combined"` = both on Y |
| `CENTRING_STRENGTH` | `30` | wheel's own centring spring while actuators are active, 0-127 (0 = off). Higher = firmer centre |
| `CONDITION_CHANGE_SECONDS` | `0.5` | Minimum interval for significant spring/damper parameter changes in seconds. Small changes may wait about 5 s. Set to 0 to disable this throttle. |
| `BASE_DAMPER` | `35` | base damping while actuators are active, 0-100 (0 = off). Higher = less swinging around the centre, but heavier steering |
| `SPRING_STRENGTH` | `0.5` | strength of spring effects from the game, 0.0-1.0 |
| `DAMPER_STRENGTH` | `0.5` | strength of damper effects from the game, 0.0-1.0 |
| `VIBRATION_STRENGTH` | `0.5` | strength of vibration effects from the game, 0.0-1.0 |
| `VIBRATION_MIN_LEVEL` | `20` | weakest vibration sent to the wheel, 0-127 |
| `FFB_MIN_LEVEL` | `20` | Constant-force scaling floor for the extended driver (LFS trial) |
| `FFB_DEADBAND` | `0.02` | constant forces below this share are ignored (`0.02` = 2%) |
| `INVERT_FFB` | `False` | set `True` if constant forces push the wrong way (does not affect the spring) |
| `RESPECT_DURATION` | `True` | end effects after the duration set by the game |
| `VIBRATION_CHANGE` | `"play"` | how a running vibration is restarted after a change: `"play"`, `"stop"` or `"upload"` |
| `ALLOW_MIDGAME_RESUME` | `False` | `True` = constant forces work again right after restarting the driver mid-game, without waiting for the game to restart the effect |
| `LOG_FFB_EVENTS` | `100` | game FFB events per kind written to `wingman_ffb_log.txt` (0 = none) |
| `DEBUG_FFB` | `False` | log outgoing commands and changed incoming status packets |

**Tuning** - change one thing at a time:

- **Centre too soft:** use a firmer setting in the game, then raise `CENTRING_STRENGTH` (50-70).
- **Wheel swings from side to side on straights:** raise `BASE_DAMPER` (50, then 70), then `FFB_DEADBAND` to `0.05`, then lower the force feedback strength in the game.
- **Steering too heavy:** lower `BASE_DAMPER` or `CENTRING_STRENGTH`.
- **Vibration too weak or too strong:** change `VIBRATION_STRENGTH`.

### Setting up a new game

1. Start `py wingman_driver_plus.py`, then the game. Assign steering, pedals and buttons to the vJoy device.
2. Switch force feedback on in the game and start at about 50%. Hold the wheel firmly when you first drive off.
3. If the wheel pulls away from the centre, stop the driver with Ctrl+C and set `INVERT_FFB = True`. This can differ from game to game.
4. Drive for a few minutes: a straight, fast corners, kerbs, grass.
5. Tune in this order, one change at a time: first the game's own settings, then the driver (see *Tuning* above).
6. Write down the values that worked, and copy `wingman_ffb_log.txt` to a name of its own, e.g. `log_gamename.txt`. The driver overwrites it at every start.

**Steering feels progressive, nervous or sluggish?** The driver passes the steering angle on linearly, so look in the game for steering linearity, sensitivity, dead zone or steering lock. How *heavy* the wheel feels is a separate matter: that is set by the force feedback settings.

| What you notice | Where to look first |
|---|---|
| Car reacts nervously around the centre | lower the game's steering sensitivity, or make its linearity less direct |
| Car hardly reacts around the centre | reduce the game's steering dead zone |
| Car turns in too suddenly at larger angles | set the game's steering linearity closer to linear |
| No force feedback at all | check whether `wingman_ffb_log.txt` stays empty: then the game sends nothing to vJoy |

Template for your notes:

```
Game:
Force feedback in the game (strength, mode):
Steering in the game (linearity, sensitivity, dead zone):
Changed driver settings:
Good:
Not good:
```

The packet formats of the new effects follow the Linux kernel's `iforce` driver (`iforce-ff.c`, Vojtech Pavlik / Johann Deneux, GPL-2.0-or-later).

## Deutsch: Erweiterte Version `wingman_driver_plus.py` (experimentell)

Öffne PowerShell im Ordner dieser README. Wechsle mit `Set-Location .\Logitech_formula_force_driver` in den Skriptordner. Wenn du nur `wingman_driver_plus.py` heruntergeladen hast, öffne PowerShell direkt dort. Starte den Treiber mit `py .\wingman_driver_plus.py`. Lass das Fenster beim Spielen offen.

Beim Beenden mit **Strg+C** versucht der Treiber, das Force Feedback abzuschalten, seine Effekte zu stoppen und die Zentrierung auf null zu setzen. Bleibt nach einem USB-Fehler Kraft am Lenkrad, trenne dessen Stromversorgung.

Wie `wingman_driver.py`, dazu Vibrationen (Sinus, Rechteck, Dreieck, Sägezahn), Feder- und Dämpfereffekte aus Spielen und eine einstellbare Grunddämpfung. Dreieck und beide Sägezahnvarianten haben am echten E-UA2 spürbar reagiert; die exakten Wellenformen wurden nicht vermessen. Federänderungen können kurzzeitig ein Lenkloch verursachen; der erweiterte Treiber begrenzt jetzt die Aktualisierungsrate. Alle 20 Hardwaretests wurden durchgeführt, siehe [Testberichte](docs/test-results/2026-12-24_E-UA2-followup.md). Reibung, Trägheit, Rampen und vom Spiel vorgegebene Hüllkurven werden nicht unterstützt.

1. Für den optionalen Hardwaretest zuerst Spiel und laufenden Treiber beenden. Dann `py wingman_driver_plus.py test` ausführen (Auswahl zum Beispiel mit `test 4 9-13` oder `test 14-20`). **Das Lenkrad kann sich von selbst bewegen - locker festhalten.**
2. In *Configure vJoy* bei Gerät 1 zusätzlich zu Constant auch Square, Sine, Triangle, Sawtooth Up, Sawtooth Down, Spring und Damper ankreuzen. Ein Bild der fertigen Einstellungen steht oben unter [Install vJoy](#2-install-vjoy).
3. `py wingman_driver_plus.py` vor dem Spiel starten.

Diese Version braucht genau `pyvjoyffb` 0.4: `py -m pip install pyvjoyffb==0.4`. Nach mehreren USB-Ausgabefehlern schaltet sie das Force Feedback ab; Lenkung und Pedale funktionieren weiter, solange die USB-Eingabe verfügbar bleibt. Bei wiederholten Lesefehlern (z. B. abgezogenem Lenkrad) endet der Treiber. Tests ohne Lenkrad: `py -m unittest -v test_wingman_driver_plus test_wingman_monitor` (64 Offline-Tests lokal bestanden; die früheren 37 auch unter Windows).

### Einstellungen

Sie stehen oben in `wingman_driver_plus.py`. Nach einer Änderung die Datei speichern und den Treiber neu starten.

| Einstellung | Standard | Bedeutung |
|---|---|---|
| `VJOY_DEVICE` | `1` | Nummer des vJoy-Geräts |
| `PEDAL_MODE` | `"separate"` | `"separate"` = Gas auf Y, Bremse auf Z; `"combined"` = beide auf Y |
| `CENTRING_STRENGTH` | `30` | eigene Zentrierfeder bei aktiven Aktuatoren, 0-127 (0 = aus). Höher = festere Mitte |
| `CONDITION_CHANGE_SECONDS` | `0.5` | Mindestabstand in Sekunden für größere Feder-/Dämpferänderungen. Kleine Änderungen können rund 5 s warten. 0 deaktiviert diese Begrenzung. |
| `BASE_DAMPER` | `35` | Grunddämpfung bei aktiven Aktuatoren, 0-100 (0 = aus). Höher = weniger Pendeln um die Mitte, aber zähere Lenkung |
| `SPRING_STRENGTH` | `0.5` | Stärke der Federeffekte aus dem Spiel, 0.0-1.0 |
| `DAMPER_STRENGTH` | `0.5` | Stärke der Dämpfereffekte aus dem Spiel, 0.0-1.0 |
| `VIBRATION_STRENGTH` | `0.5` | Stärke der Vibrationen aus dem Spiel, 0.0-1.0 |
| `VIBRATION_MIN_LEVEL` | `20` | schwächste Vibration, die ans Lenkrad geht, 0-127 |
| `FFB_MIN_LEVEL` | `20` | Unterer Skalierungswert für konstante Kräfte im erweiterten Treiber (LFS) |
| `FFB_DEADBAND` | `0.02` | konstante Kräfte unter diesem Anteil werden ignoriert (`0.02` = 2 %) |
| `INVERT_FFB` | `False` | auf `True` setzen, wenn konstante Kräfte in die falsche Richtung drücken (gilt nicht für die Feder) |
| `RESPECT_DURATION` | `True` | Effekte nach der vom Spiel gesetzten Dauer beenden |
| `VIBRATION_CHANGE` | `"play"` | Art des Neustarts, wenn sich eine laufende Vibration ändert: `"play"`, `"stop"` oder `"upload"` |
| `ALLOW_MIDGAME_RESUME` | `False` | `True` = konstante Kräfte wirken nach einem Treiber-Neustart mitten im Spiel sofort wieder, ohne auf einen neuen Startbefehl zu warten |
| `LOG_FFB_EVENTS` | `100` | FFB-Ereignisse je Art, die in `wingman_ffb_log.txt` landen (0 = keine) |
| `DEBUG_FFB` | `False` | gesendete Befehle und geänderte Statuspakete anzeigen |

**Feinabstimmung** - immer nur eine Sache auf einmal ändern:

- **Mitte zu weich:** im Spiel eine festere Einstellung wählen, dann `CENTRING_STRENGTH` erhöhen (50-70).
- **Lenkrad pendelt auf der Geraden:** `BASE_DAMPER` erhöhen (50, dann 70), danach `FFB_DEADBAND` auf `0.05`, danach die Force-Feedback-Stärke im Spiel senken.
- **Lenkung zu schwer:** `BASE_DAMPER` oder `CENTRING_STRENGTH` senken.
- **Vibration zu schwach oder zu stark:** `VIBRATION_STRENGTH` ändern.

### Ein neues Spiel einrichten

1. Erst `py wingman_driver_plus.py` starten, dann das Spiel. Lenkung, Pedale und Tasten dem vJoy-Gerät zuweisen.
2. Force Feedback im Spiel einschalten und mit etwa 50 % anfangen. Das Lenkrad beim ersten Losfahren gut festhalten.
3. Zieht das Lenkrad von der Mitte weg, den Treiber mit Strg+C beenden und `INVERT_FFB = True` setzen. Das kann von Spiel zu Spiel verschieden sein.
4. Ein paar Minuten fahren: Gerade, schnelle Kurven, Curbs, Gras.
5. In dieser Reihenfolge abstimmen und immer nur eine Sache ändern: zuerst die Einstellungen im Spiel, dann den Treiber (siehe *Feinabstimmung* oben).
6. Gute Werte notieren und `wingman_ffb_log.txt` unter eigenem Namen sichern, zum Beispiel `log_spielname.txt`. Der Treiber überschreibt sie bei jedem Start.

**Die Lenkung wirkt progressiv, nervös oder träge?** Der Treiber gibt den Lenkwinkel linear weiter. Deshalb im Spiel nach Lenkungslinearität, Empfindlichkeit, Totzone oder Lenkwinkel suchen. Wie *schwer* sich das Lenkrad dreht, ist etwas anderes: Das regeln die Force-Feedback-Einstellungen.

| Was auffällt | Wo man zuerst sucht |
|---|---|
| Auto reagiert um die Mitte nervös | Lenkempfindlichkeit im Spiel senken oder die Linearität weniger direkt einstellen |
| Auto reagiert um die Mitte kaum | Lenk-Totzone im Spiel verkleinern |
| Auto lenkt bei größerem Einschlag zu plötzlich ein | Lenkungslinearität im Spiel näher an linear stellen |
| Gar kein Force Feedback | prüfen, ob `wingman_ffb_log.txt` leer bleibt: Dann sendet das Spiel nichts an vJoy |

Vorlage für Notizen:

```
Spiel:
Force Feedback im Spiel (Stärke, Modus):
Lenkung im Spiel (Linearität, Empfindlichkeit, Totzone):
Geänderte Treiber-Einstellungen:
Gut:
Nicht gut:
```

## Troubleshooting

- **"Wheel not found"** – wheel unplugged, Zadig/WinUSB not installed, or another script (e.g. a test script) already has the wheel open. Only one program can use the wheel at a time.
- **Force feedback: OFF** – tick *Enable Effects* for device 1 in Configure vJoy.
- **No force feedback in a game** – check `wingman_ffb_log.txt` after driving. Empty = the game isn't sending FFB to vJoy. Run `vjoy_ffb_tester.py` (below) to check the rest of the chain.
- **Game sends FFB to the wrong device** – some games only use the first game controller. Make sure vJoy is the only controller in `joy.cpl`. Virtual controllers installed by other software (for example 3Dconnexion's "KMJ emulator", installed with SpaceMouse drivers) can take the first slot.
- **Wheel limp or odd after a crash** – unplug and replug the wheel.

## Test and diagnostic scripts

All need the wheel on WinUSB and `pyusb` + `libusb-package`. Close `wingman_driver.py` first (except for `vjoy_ffb_tester.py`).

| Script | Purpose |
|---|---|
| `wingman_test.py` | Guided read-only test: prompts you to move each control and reports which bytes change. `py wingman_test.py paddles` tests just the paddles. |
| `wingman_monitor.py` | Read-only I-Force packet monitor (changed bytes + status interpretation; `--all` also shows duplicates). Close the driver first. |
| `wingman_ffb_test.py` | Menu-driven force-feedback test: centring spring, left/right pushes, direction sweep and strength test. **The wheel can move on its own – hold it lightly.** |
| `vjoy_ffb_tester.py` | Acts like a game: sends constant forces to the vJoy device so you can check game → vJoy → driver → wheel. Run it *with* `wingman_driver.py` running. Needs `py -m pip install pysdl2 pysdl2-dll`. |

## Protocol notes

The wheel uses Immersion's **I-Force** protocol. The Linux kernel's `iforce` driver and its protocol notes were the starting point; see the linked technical documentation for the distinction between code-derived, reported hardware-confirmed and unverified details.

**Input** (interrupt IN, packet type `0x03`):

| Byte | Meaning |
|---|---|
| 0 | `0x03` = wheel position (`0x02` = status, sent continuously) |
| 1–2 | steering, signed 16-bit little-endian, about −2048 (left) … +2047 (right) |
| 3 | accelerator, 255 released → 0 fully pressed |
| 4 | brake, 255 released → 0 fully pressed |
| 6 | buttons: `01` left paddle, `02` right paddle, `04` top left, `08` top right, `10` bottom left, `20` bottom right |
| 7 | `f0` reportedly observed (no hat); ignored by the Python driver |

**Start-up:** vendor control IN requests `'O'`, `'M'`, `'P'`, `'B'`, `'N'` (as the Linux driver does). The wheel answers with vendor 046D, product C291, 200 bytes of effect memory and 10 effect slots.

**Force feedback** (interrupt OUT, `[command] + data`):

| Command | Data | Effect |
|---|---|---|
| `42` | `04` / `01` | enable FF (centring configured separately) / disable |
| `43` | gain 0–127 | overall gain |
| `40` | `04 01`, `03 <0–127>`, `04 01` | built-in centring spring strength |
| `03` | addr lo, addr hi, level | magnitude block |
| `02` | addr lo, addr hi, attack time (2), **attack level**, fade time (2), **fade level** | envelope block |
| `01` | id, type `00` (constant), axes `20`, duration lo/hi (ms), direction, interval (2), magnitude addr (2), envelope addr (2), delay (2) | effect |
| `41` | id, `01 01` / `00 00` | play once / stop |

Findings from testing:

- **Direction byte:** `40` (90°) pushes **left**, `C0` (270°) pushes **right**; `00` and `80` do nothing on a wheel.
- **In reported constant-force tests, strength was set by the envelope levels**, with the magnitude block fixed at full. With envelope levels of 0 there is no force at all; below about 30–35 the push is too weak to overcome the wheel's friction.
- **Duration `FFFF` reportedly did not work** – use a finite duration (the driver uses 10 s and restarts the effect while a force is held).
- According to Linux I-Force decoding, status packets `02 07 80 xx` / `02 07 00 xx` indicate effect slot 0 playing / stopped. Further real-wheel validation is needed.

## Known issues

- The right paddle on the test wheel was not detected at all by the wheel's electronics (hardware fault); it should appear as vJoy button 2 on a working wheel.
- The original `wingman_driver.py` supports constant-force effects only. The experimental `wingman_driver_plus.py` also supports spring, damper and periodic effects (see the extended version section for hardware verification status).
- Friction, inertia, ramp and game-defined envelopes are not supported by the extended driver.
- In one reported Forza Horizon 6 setup, the controls worked but vJoy received no force feedback. Other configurations remain unverified.

## Credits

- Linux kernel `iforce` driver and *I-Force protocol* documentation, for the protocol groundwork.
- [vJoy](https://github.com/BrunnerInnovation/vJoy) (BrunnerInnovation fork) for the signed virtual joystick driver.
- [pyvjoyffb](https://pypi.org/project/pyvjoyffb/) for Python vJoy bindings with force-feedback callbacks.
