"""
WingMan Formula Force (USB 046D:C291) -> vJoy bridge, with force feedback.

ERWEITERTE VERSION von wingman_driver.py (Original: PhilColbert,
github.com/PhilColbert/Logitech_formula_force_driver). Neu:
  - Vibrationen (Sinus, Rechteck, Dreieck, Saegezahn), Feder und Daempfer
  - Effekte mit fester Dauer enden von selbst
  - Staerke 0, Pause, Stop, Reset und Beenden werden korrekt behandelt
  - USB-Aussetzer: mehrere Versuche, danach nur Force Feedback aus (Lenkung laeuft weiter)
  - Testmenue:  py wingman_driver_plus.py test      (Auswahl: ... test 4 9-13)
Paketformate der neuen Effekte nach dem Linux-Treiber "iforce" (iforce-ff.c,
Vojtech Pavlik / Johann Deneux, GPL-2.0-or-later).
Am echten Lenkrad bestaetigt (Testmenue, 22.12.2026): Sinus, Rechteck, Feder,
Daempfer, Vibration + konstante Kraft gleichzeitig. Eine laufende Vibration
uebernimmt neue Werte NICHT von selbst, sie muss neu gestartet werden - alle drei
Arten in Tests 9-11 klappen, ebenso die Aenderung einer laufenden Feder (Test 13).
Spieltest mit Live for Speed erfolgreich (vJoy 2.2.2.0).
Am 24.12.2026 waren Dreieck und beide Saegezahnvarianten spuerbar (Tests 14-16).
Die genauen Wellenformen wurden nicht gemessen. Bei Federupdates kann der
Widerstand kurz nachlassen (Tests 13, 17-19). Siehe docs/test-results/.

Reads the wheel over USB (WinUSB driver installed with Zadig) and feeds a
vJoy virtual device that games can use. Constant-force effects that games
send to the vJoy device are passed on to the wheel's motor.

Requirements (Windows 11):
  1. Wheel set to WinUSB with Zadig (already done for the tests).
  2. vJoy 2.2.x (BrunnerInnovation fork) installed, device 1 configured with:
       axes X, Y, Z  |  6 buttons  |  0 POV hats
       Enable Effects ticked, with at least "Constant Force" ticked
  3. python -m pip install pyusb libusb-package pyvjoyffb==0.4
Run:  python wingman_driver_plus.py     (Ctrl+C to stop; force feedback is turned off on exit)

vJoy mapping:
  X axis  = steering
  Y axis  = accelerator (or both pedals combined - see PEDAL_MODE)
  Z axis  = brake       (unused if PEDAL_MODE = "combined")
  Buttons 1-6 = left paddle, right paddle, top left, top right, bottom left, bottom right

Wheel protocol confirmed by our tests:
  input 0x03 packet: steering bytes 1-2 (signed, about -2048..2047),
                     accelerator byte 3, brake byte 4 (255 = released),
                     buttons byte 6 bits 01..20
  push = magnitude 127 + envelope level (sets strength) + direction 0x40 left / 0xC0 right
"""
import math
from importlib.metadata import version, PackageNotFoundError
import sys
import threading
import time

import usb.core
import usb.util
import libusb_package
import pyvjoy

# ----------------------------------------------------------------- settings
VJOY_DEVICE = 1
PEDAL_MODE = "separate"     # "separate" = accel on Y, brake on Z; "combined" = both on Y
CENTRING_STRENGTH = 30      # wheel's own centring spring while running, 0..127 (0 = off)
FFB_MIN_LEVEL = 35          # weakest push level the wheel can feel (our test: 30 = nothing, 70 = weak)
FFB_DEADBAND = 0.02         # game forces below 2% are treated as zero
INVERT_FFB = False          # set True if forces come out the wrong way in a game
LOG_FFB_EVENTS = 100        # game FFB events PER KIND to write to wingman_ffb_log.txt (0 = none)
DEBUG_FFB = False           # print outgoing force commands and changed incoming status packets

# --- neu: Staerke der zusaetzlichen Effekte, 0.0 (aus) bis 1.0 (voll)
VIBRATION_STRENGTH = 0.5
SPRING_STRENGTH = 0.5
DAMPER_STRENGTH = 0.5
BASE_DAMPER = 35            # staendige Grunddaempfung gegen Pendeln um die Mitte, 0 (aus) bis 100
VIBRATION_MIN_LEVEL = 20    # schwaechste Vibration, die gesendet wird (0..127)
VIBRATION_CHANGE = "play"   # Neustart nach Aenderung: "play", "stop" oder "upload" (Tests 9, 10, 11)
CONDITION_CHANGE_SECONDS = 0.5  # Mindestabstand fuer Parameteraenderungen laufender Federn/Daempfer, 0 = ungebremst
RESPECT_DURATION = True     # Effekte nach ihrer vom Spiel gesetzten Dauer beenden
ALLOW_MIDGAME_RESUME = False # opt-in: start constant effects without an explicit START report
# --------------------------------------------------------------------------

VID, PID = 0x046D, 0xC291
EFFECT_ID = 0
MAG_ADDR = 0x0000
ENV_ADDR = 0x0002
EFFECT_DURATION_MS = 10000    # 10 s - the tests that worked used 1-2 s; 0xFFFF did not work
REFRESH_SECONDS = 5           # re-start the push this often while a force is held
VJOY_MAX = 0x8000

# Zusaetzliche Effektplaetze im Lenkrad. Speicher: 200 Byte, 10 Effekte.
# Blockgroessen wie im Linux-Treiber: Periode 12, Huellkurve 14, Bedingung 8 Byte.
# Platz 0 (konstante Kraft) belegt 0x00-0x0F.
PERIODIC_SLOTS = [(1, 0x10, 0x1C), (2, 0x2A, 0x36), (3, 0x44, 0x50)]   # (id, Periode, Huellkurve)
SPRING_SLOT = (4, 0x5E, 0x66)                                          # (id, X-Block, Y-Block)
DAMPER_SLOT = (5, 0x6E, 0x76)
USB_RETRIES = 5               # so viele USB-Fehler in Folge, bis aufgegeben wird
USB_RETRY_SECONDS = 0.05      # Pause zwischen den Versuchen
UPDATE_SECONDS = 0.05         # Vibration/Feder/Daempfer hoechstens 20x pro Sekunde aendern

# Effekttypen von vJoy -> Wellenform-Code des Lenkrads
ET_CONSTANT, ET_SPRING, ET_DAMPER = 1, 8, 9
WAVES = {3: 0x20, 4: 0x22, 5: 0x21, 6: 0x23, 7: 0x24}    # Rechteck, Sinus, Dreieck, Saege auf/ab
# Pakettypen von vJoy
PT_EFFECT, PT_COND, PT_PERIOD, PT_CONST = 0x01, 0x03, 0x04, 0x05
PT_OP, PT_FREE, PT_CTRL, PT_GAIN = 0x0A, 0x0B, 0x0C, 0x0D


def lo(v): return v & 0xFF
def hi(v): return (v >> 8) & 0xFF


# ============================================================== wheel (USB)
class Wheel:
    def __init__(self):
        dev = libusb_package.find(idVendor=VID, idProduct=PID)
        if dev is None:
            sys.exit("Wheel not found. Is it plugged in and set to WinUSB in Zadig?")
        dev.set_configuration()
        intf = dev.get_active_configuration()[(0, 0)]
        eps = list(intf)
        self.ep_in = next(e for e in eps if usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)
        self.ep_out = next(e for e in eps if usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT)
        self.dev = dev
        self.write_lock = threading.Lock()

    def send(self, cmd, *data):
        pkt = bytes([cmd, *data])
        if DEBUG_FFB:
            print("  ->", pkt.hex(" "))
        with self.write_lock:
            self.dev.write(self.ep_out.bEndpointAddress, pkt, timeout=500)

    def query(self, letter):
        try:
            return bytes(self.dev.ctrl_transfer(0xC1, ord(letter), 0, 0, 16, timeout=1000))
        except usb.core.USBError:
            return None

    def start_up(self):
        for _ in range(20):                       # wait for the wheel to answer, as the Linux driver does
            if self.query("O") is not None:
                break
            time.sleep(0.25)
        for letter in "MPBN":
            self.query(letter)

    def read(self):
        try:
            return bytes(self.dev.read(self.ep_in.bEndpointAddress, self.ep_in.wMaxPacketSize, timeout=100))
        except usb.core.USBTimeoutError:
            return None

    # --- force feedback commands (all confirmed in wingman_ffb_test.py)
    def ffb_enable(self, on):
        self.send(0x42, 0x04 if on else 0x01)

    def ffb_gain(self, g):
        self.send(0x43, g & 0x7F)

    def centring(self, strength):
        self.send(0x40, 0x04, 0x01)
        self.send(0x40, 0x03, strength & 0x7F)
        self.send(0x40, 0x04, 0x01)

    def set_push_strength(self, level):
        self.send(0x02, lo(ENV_ADDR), hi(ENV_ADDR), 0, 0, level & 0x7F, 0, 0, level & 0x7F)

    def upload_push(self, left, level):
        """Same order as the test that worked: magnitude, envelope, effect."""
        self.send(0x03, lo(MAG_ADDR), hi(MAG_ADDR), 0x7F)
        self.set_push_strength(level)
        self.send(0x01, EFFECT_ID, 0x00, 0x20,
                  lo(EFFECT_DURATION_MS), hi(EFFECT_DURATION_MS),
                  0x40 if left else 0xC0,
                  0, 0,
                  lo(MAG_ADDR), hi(MAG_ADDR),
                  lo(ENV_ADDR), hi(ENV_ADDR),
                  0, 0)

    def play(self, effect_id=EFFECT_ID):
        self.send(0x41, effect_id, 0x01, 0x01)

    def stop(self, effect_id=EFFECT_ID):
        self.send(0x41, effect_id, 0x00, 0x00)

    # --- neu, nach iforce-ff.c
    def _core(self, effect_id, kind, axes, direction, mod1, mod2):
        self.send(0x01, effect_id, kind, axes,
                  lo(EFFECT_DURATION_MS), hi(EFFECT_DURATION_MS), direction,
                  0, 0, lo(mod1), hi(mod1), lo(mod2), hi(mod2), 0, 0)

    def set_periodic(self, slot, level, offset, phase, period):
        """level 0..127, offset -127..127, phase 0..255, period in ms.
        Die Staerke steht in Magnitude UND Huellkurve: bei der konstanten Kraft
        zaehlt am echten Lenkrad nur die Huellkurve, laut Linux-Treiber die Magnitude."""
        _, per, env = slot
        self.send(0x04, lo(per), hi(per), level & 0x7F, offset & 0xFF, phase & 0xFF, lo(period), hi(period))
        self.send(0x02, lo(env), hi(env), 0, 0, level & 0x7F, 0, 0, level & 0x7F)

    def start_periodic(self, slot, wave, left, params):
        self.set_periodic(slot, *params)
        self._core(slot[0], wave, 0x20, 0x40 if left else 0xC0, slot[1], slot[2])
        self.play(slot[0])

    def change_periodic(self, slot, wave, left, params, mode=None):
        """Laufende Vibration aendern. Neue Werte allein ignoriert das Lenkrad."""
        mode = mode or VIBRATION_CHANGE
        if mode == "upload":
            self.start_periodic(slot, wave, left, params)
            return
        self.set_periodic(slot, *params)
        if mode == "stop":
            self.stop(slot[0])
        self.play(slot[0])

    def change_condition(self, slot, params):
        self.set_condition(slot, *params)
        self.play(slot[0])

    def set_condition(self, slot, right_k, left_k, center, deadband, right_sat, left_sat):
        """k -100..100, center -500..500, deadband 0..1000, sat 0..100"""
        self.send(0x05, lo(slot[1]), hi(slot[1]), right_k & 0xFF, left_k & 0xFF,
                  center & 0xFF, (center >> 8) & 0xFF, lo(deadband), hi(deadband), right_sat, left_sat)

    def start_condition(self, slot, kind, params):
        self.set_condition(slot, *params)
        self.send(0x05, lo(slot[2]), hi(slot[2]), 0, 0, 0, 0, 0, 0, 0, 0)      # Y-Achse: nichts
        self._core(slot[0], kind, 0xC0, 0, slot[1], slot[2])
        self.play(slot[0])

    def stop_all(self):
        errors = []
        for effect_id in range(6):
            try:
                self.stop(effect_id)
            except Exception as exc:
                errors.append((effect_id, exc))
        if errors:
            raise RuntimeError(f"Failed to stop some effects: {errors}")

    def shutdown(self):
        """Try every shutdown operation independently, even after USB errors."""
        errors = []
        for action in (lambda: self.ffb_enable(False), self.stop_all,
                       lambda: self.centring(0), lambda: self.ffb_enable(False)):
            try:
                action()
            except Exception as exc:
                errors.append(exc)
        if errors:
            print("Force feedback shutdown errors:", errors,
                  "- disconnect the wheel power if forces remain.")
        return not errors


# ===================================================== game force feedback
class FfbLog:
    """Schreibt je Ereignisart die ersten 'limit' Ereignisse mit."""
    def __init__(self, limit):
        self.limit = limit
        self.count = {}
        self.f = open("wingman_ffb_log.txt", "w") if limit else None
        self.lock = threading.Lock()

    def write(self, kind, *parts):
        with self.lock:
            if not self.f:
                return
            n = self.count[kind] = self.count.get(kind, 0) + 1
            if n > self.limit:
                return
            self.f.write(f"{time.strftime('%H:%M:%S')} {kind} " + " ".join(str(p) for p in parts) + "\n")
            self.f.flush()

    def close(self):
        with self.lock:
            if self.f:
                self.f.close()
                self.f = None


def field(obj, *names, default=None):
    """Read a value from vJoy FFB data - works for dicts and for the
    ctypes structures the pyvjoy library actually passes."""
    for n in names:
        if isinstance(obj, dict):
            if n in obj:
                return obj[n]
        elif hasattr(obj, n):
            return getattr(obj, n)
    return default


def direction_component(effect):
    """How much of an effect's direction lies along the wheel's axis (-1..1).
    DirectInput convention: direction = where the force comes FROM, so 90 deg (east)
    pushes the wheel left - which matches the wheel's own 0x40 = left.
    vJoy versions report direction in different units, so several are handled."""
    get = lambda *names: field(effect, *names)
    polar = get("Polar", "polar")
    dirx = get("DirX", "dirX", "dir_x")
    direction = get("Direction", "direction")
    if polar is not None and not polar and dirx is not None:      # cartesian
        if 127 < dirx < 256:
            dirx -= 256                                            # two's complement byte
        return 1.0 if dirx > 0 else -1.0 if dirx < 0 else 0.0
    if direction is None and dirx is not None:
        # vJoy 2.2 puts the polar direction in DirX, 0..32767 = 0..360 deg
        # (seen in our log: 8191 = 90 deg, 24575 = 270 deg)
        return math.sin(math.radians(dirx * 360.0 / 32768.0))
    if direction is None:
        return 1.0                                                 # no direction given: assume 90 deg
    if direction <= 255:
        deg = direction * 360.0 / 256.0
    elif direction <= 36000:
        deg = direction / 100.0
    else:
        deg = direction * 360.0 / 65536.0
    return math.sin(math.radians(deg))


def clamp(v, low, high):
    return max(low, min(high, v))


class Effect:
    """Was das Spiel fuer einen Effektblock eingestellt hat."""
    def __init__(self):
        self.kind = None           # ET_... ; None = noch kein Effektbericht gesehen
        self.magnitude = None      # konstante Kraft, -10000..10000
        self.dircomp = 1.0
        self.gain = 1.0
        self.duration = None       # Sekunden, None = unendlich
        self.period = None         # (magnitude, offset, phase, period)
        self.cond = None           # (posK, negK, center, deadband, posSat, negSat)
        self.playing = False
        self.seen_op = False
        self.started = 0.0
        self.start_id = 0          # generation of the last explicit START
        self.run_id = 0            # generation of the last START while NOT running
        self.loops = 1             # None = endlos

    def active(self, now):
        if not self.playing:
            return False
        if not RESPECT_DURATION or not self.seen_op or self.duration is None or self.loops is None:
            return True
        if now - self.started >= self.duration * self.loops:
            self.playing = False   # expiry is final until the next START
        return self.playing


class FfbState:
    """Collects what the game asks for; a worker thread turns it into wheel commands."""
    def __init__(self, log):
        self.lock = threading.Lock()
        self.changed = threading.Event()
        self.log = log
        self.effects = {}
        self.start_id = 0          # never reuse a generation, even after FREE/RESET
        self.device_gain = 1.0
        self.enabled = True
        self.paused = False
        self.pause_started = None
        self.allow_implicit_start = ALLOW_MIDGAME_RESUME

    # ---- vom Spiel (vJoy-Callback)
    def packet(self, data, reptype):
        if reptype == PT_CTRL:
            self.log.write("ctrl", data)
        elif reptype == PT_GAIN:
            self.log.write("gain", data)
        elif reptype == PT_FREE:
            self.log.write("free", data)
        else:
            names = {PT_EFFECT: "effect", PT_COND: "condition", PT_PERIOD: "periodic",
                     PT_CONST: "constant", PT_OP: "effect_op"}
            self.log.write(names.get(reptype, f"other_{reptype:02x}"), data)
        with self.lock:
            if reptype == PT_CTRL:
                self._ctrl(data)
            elif reptype == PT_GAIN:
                self.device_gain = clamp(data / 255.0, 0.0, 1.0)
            elif reptype == PT_FREE:
                self.effects.pop(data, None)
            else:
                idx = field(data, "EffectBlockIndex", default=0)
                if idx and reptype in (PT_EFFECT, PT_COND, PT_PERIOD, PT_CONST, PT_OP):
                    self._effect_packet(self.effects.setdefault(idx, Effect()), data, reptype)
        self.changed.set()

    def _ctrl(self, ctrl):
        if ctrl == 1:                      # enable actuators
            self.enabled = True
        elif ctrl == 2:                    # disable actuators
            self.enabled = False
        elif ctrl == 3:                    # stop all game effects
            self.allow_implicit_start = False
            for e in self.effects.values():
                e.playing = False
                e.seen_op = True
        elif ctrl == 4:                    # reset
            # PID device reset: clears pause, ENABLES all actuators, clears all effects
            self.effects.clear()
            self.allow_implicit_start = False
            self.enabled = True
            self.paused = False
            self.pause_started = None
        elif ctrl == 5 and not self.paused:
            self.paused = True
            self.pause_started = time.monotonic()
        elif ctrl == 6 and self.paused:
            now = time.monotonic()
            if self.pause_started is not None:
                for e in self.effects.values():
                    if e.playing and e.seen_op:
                        e.started += now - max(self.pause_started, e.started)
            self.paused = False
            self.pause_started = None

    def actuators_active(self):
        with self.lock:
            return self.enabled and not self.paused and self.device_gain > 0

    def _effect_now(self, e):
        """Current time on the effect's clock, which stands still while paused."""
        if self.paused and self.pause_started is not None:
            return max(self.pause_started, e.started)
        return time.monotonic()

    def _effect_packet(self, e, data, reptype):
        get = lambda name, default=0: field(data, name, default=default)
        if reptype == PT_EFFECT:
            # Check the old duration first, even if the worker has not polled
            # this effect yet. While paused, elapsed effect time is frozen.
            now = self._effect_now(e)
            e.active(now)
            e.kind = get("EffectType")
            e.dircomp = direction_component(data)
            g = get("Gain", 255)
            e.gain = clamp(g / 255.0, 0.0, 1.0)
            ms = get("Duration")
            e.duration = None if ms in (0, 0x7FFF, 0xFFFF) else ms / 1000.0
            e.active(now)          # a shorter duration can end the effect now
        elif reptype == PT_CONST:
            e.magnitude = get("Magnitude")
            # If this program was restarted mid-game, it missed the game's one-off
            # "start" message. Treat updates for an effect never seen start/stop as playing.
            if self.allow_implicit_start and not e.seen_op:
                e.playing = True
        elif reptype == PT_PERIOD:
            e.period = (get("Magnitude"), get("Offset"), get("Phase"), get("Period"))
        elif reptype == PT_COND:
            if get("isY") & 0x0F == 0:     # nur die X-Achse (Lenkung)
                e.cond = (get("PosCoeff"), get("NegCoeff"), get("CenterPointOffset"),
                          get("DeadBand"), get("PosSatur"), get("NegSatur"))
        elif reptype == PT_OP:
            self.allow_implicit_start = False
            op = get("EffectOp")           # 1 start, 2 solo start, 3 stop
            e.seen_op = True
            if op in (1, 2):
                if op == 2:
                    for other in self.effects.values():
                        other.playing = False
                        other.seen_op = True
                running = e.active(self._effect_now(e))
                e.playing = True
                e.started = time.monotonic()
                self.start_id += 1
                e.start_id = self.start_id
                if not running:            # START on a running effect begins no new run
                    e.run_id = self.start_id
                n = get("LoopCount", 1)
                e.loops = None if n >= 255 else max(1, n)
            else:
                e.playing = False

    # ---- fuer den Worker
    def _active(self):
        if not self.enabled or self.paused or self.device_gain <= 0:
            return []
        now = time.monotonic()
        return [(i, e) for i, e in self.effects.items() if e.active(now)]

    def force(self):
        """Total constant force, -1..1, positive = push left."""
        with self.lock:
            total = sum(e.magnitude / 10000.0 * e.dircomp * e.gain
                        for _, e in self._active()
                        if e.magnitude is not None and e.kind in (None, ET_CONSTANT))
            return clamp(total * self.device_gain, -1.0, 1.0)

    def periodics(self):
        """{idx: (wave, left, start_id, (level, offset, phase, period))}, staerkste zuerst"""
        out = []
        with self.lock:
            for idx, e in self._active():
                if e.kind not in WAVES or not e.period:
                    continue
                mag, offset, phase, period = e.period
                k = e.gain * self.device_gain * clamp(VIBRATION_STRENGTH, 0.0, 1.0) * abs(e.dircomp)
                m = clamp(mag / 10000.0, 0.0, 1.0) * k
                if m < 0.01 or period <= 0:
                    continue
                level = round(VIBRATION_MIN_LEVEL + (127 - VIBRATION_MIN_LEVEL) * m)
                left = (e.dircomp >= 0) != INVERT_FFB     # Richtung dreht nur das Vorzeichen
                out.append((level, idx, (WAVES[e.kind], left, e.start_id,
                            (level, round(clamp(offset / 10000.0, -1.0, 1.0) * k * 127),
                             int(phase * 256 / 36000) & 0xFF, clamp(period, 1, 0xFFFF)))))
        out.sort(key=lambda t: -t[0])
        return {idx: spec for _, idx, spec in out[:len(PERIODIC_SLOTS)]}

    def condition(self, kind, strength):
        """Staerkste aktive Feder bzw. staerkster Daempfer, in Lenkrad-Einheiten, oder None"""
        return self.condition_state(kind, strength)[0]

    def condition_state(self, kind, strength):
        """(Werte wie condition(), Laeufe). Laeufe = run_ids aller Effekte dieser Art, die
        gerade Kraft liefern. Aendert sich die Menge, hat ein Effekt begonnen oder geendet;
        bleibt sie gleich, haben sich hoechstens Parameter geaendert."""
        best, runs = None, set()
        with self.lock:
            for _, e in self._active():
                if e.kind != kind or not e.cond:
                    continue
                pos, neg, center, dead, psat, nsat = e.cond
                k = e.gain * self.device_gain * clamp(strength, 0.0, 1.0) / 100.0
                rk, lk = (clamp(round(c * k), -100, 100) for c in (pos, neg))
                if not rk and not lk:
                    continue
                # DirectInput saturation is an actual force limit, including zero.
                sat = lambda value: clamp(round(value * k), 0, 100)
                rs, ls = sat(psat), sat(nsat)
                rk = rk if rs else 0
                lk = lk if ls else 0
                if not rk and not lk:
                    continue
                spec = (rk, lk, clamp(round(center / 20), -500, 500), clamp(round(dead / 10), 0, 1000),
                        rs, ls)
                runs.add(e.run_id)
                if best is None or abs(rk) + abs(lk) > abs(best[0]) + abs(best[1]):
                    best = spec
        return best, frozenset(runs)


class ExtraEffects:
    """Haelt Vibration, Feder und Daempfer im Lenkrad auf dem Stand des Spiels."""
    def __init__(self, wheel, state, base_damper=0, manage_centring=False):
        self.wheel, self.state = wheel, state
        self.base_damper = int(clamp(base_damper, 0, 100))
        self.manage_centring = manage_centring
        self.slot_of = {}      # Effektblock des Spiels -> Platz im Lenkrad
        self.sent = {}         # Platz-ID -> [zuletzt gesendete Werte, Zeit des letzten (Neu-)Starts, Laeufe]
        self.phase = {}        # Platz-ID -> (Phase 0..255, Periode in ms) beim letzten (Neu-)Start
        self.next_update = 0.0
        self.last_centring = None

    def _sync(self, slot, spec, start, update, due=lambda old, new, age: True, runs=None):
        """spec None = aus; spec[0] = Grundtyp, spec[1] = laufend aenderbare Werte.
        runs = Lebenszyklus: Hat seit dem letzten Abgleich ein Effekt begonnen oder
        geendet, gelten neue Werte sofort. due bremst nur Parameteraenderungen."""
        sid, now = slot[0], time.monotonic()
        old = self.sent.get(sid)
        if spec is None:
            if old:
                self.wheel.stop(sid)
                del self.sent[sid]
            return
        if old is None or old[0] is None or old[0][0] != spec[0]:
            self.sent[sid] = [None, now, runs]    # bei USB-Fehler naechstes Mal neu starten
            if old is not None and old[0] is not None:
                self.wheel.stop(sid)             # explicit restart (or changed type)
            start()
            self.sent[sid] = [spec, now, runs]
            return
        age = now - old[1]
        if ((old[0][1] != spec[1] and (runs != old[2] or due(old[0][1], spec[1], age)))
                or age > REFRESH_SECONDS):
            update()
            self.sent[sid] = [spec, now, runs]
        else:
            old[2] = runs          # Wechsel ohne Wirkung auf die Werte: nichts zu senden

    @staticmethod
    def _vibration_due(old, new, age):
        """Jede Aenderung startet die Schwingung neu - deshalb nicht oefter als noetig:
        Aenderungen ab 2 Stufen nach 0,1 s, kleinere erst nach 0,25 s.
        (Mit Schwelle 4 war ein Anschwellen am Lenkrad als Stufen spuerbar.)"""
        big = (abs(new[0] - old[0]) >= 2 or abs(new[1] - old[1]) >= 2
               or new[2] != old[2] or abs(new[3] - old[3]) > 0.05 * old[3])
        return age >= (0.1 if big else 0.25)

    @staticmethod
    def _condition_due(old, new, age):
        """Nur fuer Parameter laufender Effekte; Beginn und Ende erkennt _sync an runs.
        Jede Aenderung kann den Widerstand kurz aussetzen lassen (Tests 13, 17, 18).
        Deutliche Aenderungen gibt es deshalb hoechstens alle CONDITION_CHANGE_SECONDS,
        kleine kommen mit der naechsten Auffrischung (REFRESH_SECONDS) mit.
        Wechselt eine Seite das Vorzeichen oder von/auf 0, gilt das sofort: Die alte
        Kraft wuerde sonst in die falsche Richtung weiterwirken."""
        if CONDITION_CHANGE_SECONDS <= 0:
            return True
        sign = lambda v: (v > 0) - (v < 0)
        if any(sign(old[i]) != sign(new[i]) for i in (0, 1)):
            return True
        # Kraft rechts/links, Mitte, Totzone, Grenze rechts/links
        big = any(abs(n - o) >= step for o, n, step in zip(old, new, (5, 5, 10, 20, 5, 5)))
        return big and age >= CONDITION_CHANGE_SECONDS

    def _with_base_damper(self, params):
        """Eine Seite des Spiels zaehlt nur, wenn Kraft UND Grenze mindestens die
        Grunddaempfung erreichen. Mitte und Totzone gibt es im Lenkrad nur einmal fuer
        beide Seiten, sie gehoeren zur Kraft des Spiels:
          beide Seiten stark genug -> Spieldaempfer vollstaendig, samt Mitte/Totzone
          nur eine, ohne Mitte/Totzone -> je Seite der staerkere
          sonst -> nur Grunddaempfung, denn die Spielseite wuerde ohne ihre Mitte/Totzone
                   auch dort bremsen, wo das Spiel es nicht will, und mit ihnen haette
                   die andere Seite keine durchgehende Grunddaempfung"""
        base = self.base_damper
        only_base = (base, base, 0, 0, base, base)
        if params is None:
            return only_base
        rk, lk, center, dead, rs, ls = params
        right, left = min(rk, rs) >= base, min(lk, ls) >= base
        if right and left:
            return params
        if center or dead:
            return only_base
        return (rk if right else base, lk if left else base, 0, 0,
                rs if right else base, ls if left else base)

    def _start_vibration(self, slot, wave, left, params):
        self.phase[slot[0]] = (params[2], params[3])
        self.wheel.start_periodic(slot, wave, left, params)

    def _change_vibration(self, slot, wave, left, params):
        """Neustart dort, wo die Schwingung gerade steht, damit es keinen Sprung gibt."""
        level, offset, requested_phase, period = params
        phase0, old_period = self.phase[slot[0]]
        old_spec = self.sent[slot[0]]
        elapsed_ms = (time.monotonic() - old_spec[1]) * 1000.0
        # Honor a new requested phase; otherwise preserve approximate continuity.
        if requested_phase != old_spec[0][1][2]:
            phase = requested_phase
        else:
            phase = int(phase0 + 256 * elapsed_ms / old_period) & 0xFF
        self.wheel.change_periodic(slot, wave, left, (level, offset, phase, period))
        self.phase[slot[0]] = (phase, period)

    def mark_uncertain(self):
        """Nach einem USB-Fehler: alles, was laufen koennte, neu senden oder stoppen."""
        now = time.monotonic()
        for sid in self.sent:
            self.sent[sid] = [None, now, None]
        self.last_centring = None
        self.next_update = 0.0

    def step(self):
        now = time.monotonic()
        if now < self.next_update:
            return
        self.next_update = now + UPDATE_SECONDS
        w = self.wheel
        active = self.state.actuators_active()
        centring = int(clamp(CENTRING_STRENGTH, 0, 127)) if active else 0
        if self.manage_centring and centring != self.last_centring:
            w.centring(centring)
            self.last_centring = centring
        wanted = self.state.periodics()
        for idx in [i for i in self.slot_of if i not in wanted]:
            slot = self.slot_of[idx]
            self._sync(slot, None, None, None)
            del self.slot_of[idx]
        for idx, (wave, left, start_id, params) in wanted.items():
            if idx not in self.slot_of:
                self.slot_of[idx] = next(s for s in PERIODIC_SLOTS if s not in self.slot_of.values())
            slot = self.slot_of[idx]
            self._sync(slot, ((wave, left, start_id), params),
                       lambda: self._start_vibration(slot, wave, left, params),
                       lambda: self._change_vibration(slot, wave, left, params),
                       self._vibration_due)
        for slot, et, kind, strength in ((SPRING_SLOT, ET_SPRING, 0x40, SPRING_STRENGTH),
                                         (DAMPER_SLOT, ET_DAMPER, 0x41, DAMPER_STRENGTH)):
            params, runs = self.state.condition_state(et, strength)
            if active and et == ET_DAMPER and self.base_damper:
                params = self._with_base_damper(params)
            self._sync(slot, (kind, params) if params else None,
                       lambda: w.start_condition(slot, kind, params),
                       lambda: w.change_condition(slot, params),
                       self._condition_due, runs)


def ffb_worker(wheel, state, stop_event):
    """Only USB writer while running. Always switches the forces off when it ends;
    steering and pedals are handled by the main thread and keep working."""
    try:
        ffb_loop(wheel, state, stop_event)
    finally:
        stop_event.set()
        wheel.shutdown()


def ffb_loop(wheel, state, stop_event):
    playing = False
    last_left = None
    last_level = None
    last_play = 0.0
    errors = 0
    extra = ExtraEffects(wheel, state, BASE_DAMPER, manage_centring=True)
    while not stop_event.is_set():
        state.changed.wait(UPDATE_SECONDS)
        state.changed.clear()
        if stop_event.is_set():
            break
        try:
            f = state.force()
            if INVERT_FFB:
                f = -f
            if f == 0.0 or abs(f) < FFB_DEADBAND:
                if playing:
                    wheel.stop()
                    playing = False
            else:
                left = f > 0
                level = round(FFB_MIN_LEVEL + (127 - FFB_MIN_LEVEL) * abs(f))
                now = time.monotonic()
                if not playing or left != last_left:
                    wheel.upload_push(left, level)
                    wheel.play()
                    last_play = now
                elif level != last_level:
                    wheel.set_push_strength(level)
                    wheel.play()
                    last_play = now
                elif now - last_play > REFRESH_SECONDS:
                    wheel.play()
                    last_play = now
                playing, last_left, last_level = True, left, level
            extra.step()
            errors = 0
        except (usb.core.USBError, OSError) as e:
            errors += 1
            if errors >= USB_RETRIES:
                print("Force feedback switched OFF after repeated errors:", repr(e),
                      "\nSteering and pedals continue if USB input is still available. Restart the driver to get forces back.")
                break
            print(f"Error sending force to the wheel (attempt {errors}/{USB_RETRIES}):", repr(e))
            # The failed command may or may not have arrived: assume the push is
            # playing with unknown settings, so it gets re-uploaded or stopped.
            playing, last_left = True, None
            extra.mark_uncertain()
            stop_event.wait(USB_RETRY_SECONDS)
            continue
        stop_event.wait(0.02)                  # at most ~50 updates a second


# ================================================================ Testmenue
def parse_test_selection(args, count):
    """["4", "9-13"] -> {4, 9, 10, 11, 12, 13}; ohne Angabe alle Tests."""
    only = set()
    for arg in args:
        first, dash, last = arg.partition("-")
        try:
            a, b = int(first), int(last if dash else first)
        except ValueError:
            a, b = 0, 0
        if not 1 <= a <= b <= count:
            sys.exit(f"Ungueltige Testauswahl: {arg}\n"
                     f"Erlaubt sind Nummern von 1 bis {count}, zum Beispiel: test 4 9-13")
        only.update(range(a, b + 1))
    return only or set(range(1, count + 1))


def test_menu():
    """Loest die neuen Effekte einzeln aus - ohne Spiel und ohne vJoy."""
    global DEBUG_FFB
    DEBUG_FFB = True
    p1 = PERIODIC_SLOTS[0]
    results = []

    def vibration(wave, period, level=45):
        wheel.start_periodic(p1, wave, True, (level, 0, 0, period))
        time.sleep(2)
        wheel.stop(p1[0])

    def compare():
        for level in (30, 70):
            wheel.start_periodic(p1, 0x22, True, (level, 0, 0, 60))
            time.sleep(1.5)
            wheel.stop(p1[0])
            time.sleep(0.8)

    def level_change(mode):
        wheel.start_periodic(p1, 0x22, True, (30, 0, 0, 60))
        time.sleep(1.5)
        wheel.change_periodic(p1, 0x22, True, (70, 0, 0, 60), mode)
        time.sleep(1.5)
        wheel.stop(p1[0])

    def swell():
        """Wie im Spiel: die Staerke steigt laufend, ueber denselben Weg wie im Betrieb."""
        state = FfbState(FfbLog(0))
        e = state.effects[1] = Effect()
        e.kind, e.playing = 4, True
        extra = ExtraEffects(wheel, state)
        for n in range(80):
            e.period = (2000 + 100 * n, 0, 0, 60)
            extra.step()
            time.sleep(0.05)
        e.playing = False
        extra.next_update = 0.0
        extra.step()

    def spring_change():
        wheel.start_condition(SPRING_SLOT, 0x40, (20, 20, 0, 0, 20, 20))
        time.sleep(4)
        wheel.change_condition(SPRING_SLOT, (80, 80, 0, 0, 80, 80))
        time.sleep(4)
        wheel.stop(SPRING_SLOT[0])

    def spring_change_variant(mode):
        """Compare with test 13: same coefficients and timing, different update."""
        weak = (20, 20, 0, 0, 20, 20)
        strong = (80, 80, 0, 0, 80, 80)
        wheel.start_condition(SPRING_SLOT, 0x40, weak)
        try:
            time.sleep(4)
            if mode == "parameters":
                # Does the firmware adopt new coefficients without replay?
                wheel.set_condition(SPRING_SLOT, *strong)
            elif mode == "stop":
                wheel.set_condition(SPRING_SLOT, *strong)
                wheel.stop(SPRING_SLOT[0])
                wheel.play(SPRING_SLOT[0])
            elif mode == "upload":
                wheel.start_condition(SPRING_SLOT, 0x40, strong)
            else:
                raise ValueError(f"Unknown spring update mode: {mode}")
            time.sleep(4)
        finally:
            wheel.stop(SPRING_SLOT[0])

    def status_test():
        """Sample raw status before, during and after a modest vibration.

        Linux I-Force interpretation only: do not use status to control the
        motor or infer a per-command acknowledgement. No additional reader
        operates concurrently with this menu.
        """
        start = time.monotonic()
        sid = p1[0]
        counts = {}
        with open("wingman_status_test.txt", "w", encoding="utf-8-sig") as f:
            f.write(f"Status test: slot {sid}, sine 5 Hz, level 35, 2 s active\n")
            f.write("Elapsed(s) phase raw USB packet [Linux interpretation]\n")

            def sample(phase, seconds):
                counts[phase] = [0, 0, 0]  # status packets, target playing, target stopped
                f.write(f"# {time.monotonic() - start:.3f}s: {phase}\n")
                deadline = time.monotonic() + seconds
                while time.monotonic() < deadline:
                    packet = wheel.read()
                    if not packet or packet[0] != 0x02:
                        continue
                    counts[phase][0] += 1
                    decoded = ""
                    if len(packet) >= 3:
                        effect = packet[2] & 0x7f
                        playing = bool(packet[2] & 0x80)
                        decoded = f" flags=0x{packet[1]:02x} slot={effect} playing={int(playing)}"
                        if effect == sid:
                            counts[phase][1 if playing else 2] += 1
                    f.write(f"{time.monotonic() - start:.3f} {phase} {packet.hex(' ')}{decoded}\n")
                total, playing, stopped = counts[phase]
                f.write(f"# {phase}: {total} status packets; target slot: {playing} playing, {stopped} stopped\n")
                f.flush()
                print(f"  {phase}: {total} status packets; slot {sid}: {playing} playing, {stopped} stopped")

            sample("before", 0.6)
            try:
                f.write(f"# {time.monotonic() - start:.3f}s: START slot {sid}\n")
                wheel.start_periodic(p1, 0x22, True, (35, 0, 0, 200))
                sample("during", 2.0)
            finally:
                f.write(f"# {time.monotonic() - start:.3f}s: STOP slot {sid}\n")
                wheel.stop(sid)
            sample("after", 0.8)
        print("  Statusmitschnitt gespeichert in wingman_status_test.txt")

    def condition(slot, kind, k):
        wheel.start_condition(slot, kind, (k, k, 0, 0, k, k))
        time.sleep(6)
        wheel.stop(slot[0])

    def both():
        wheel.upload_push(True, 60)
        wheel.play()
        wheel.start_periodic(p1, 0x22, True, (40, 0, 0, 60))
        time.sleep(2)
        wheel.stop()
        wheel.stop(p1[0])

    tests = [
        ("Vibration langsam (Sinus, 5 pro Sekunde, 2 s)", lambda: vibration(0x22, 200)),
        ("Vibration schnell (Sinus, 25 pro Sekunde, 2 s)", lambda: vibration(0x22, 40)),
        ("Vibration Rechteck (10 pro Sekunde, 2 s)", lambda: vibration(0x20, 100)),
        ("Zwei getrennte Vibrationen: Ist die zweite staerker?", compare),
        ("Feder schwach, 6 s: Lenkrad drehen und loslassen", lambda: condition(SPRING_SLOT, 0x40, 30)),
        ("Feder mittel, 6 s: Lenkrad drehen und loslassen", lambda: condition(SPRING_SLOT, 0x40, 60)),
        ("Daempfer mittel, 6 s: zuegig hin und her drehen", lambda: condition(DAMPER_SLOT, 0x41, 60)),
        ("Druck nach links UND Vibration gleichzeitig, 2 s", both),
        ("Variante A (play), 3 s: Wird die Vibration nach der Haelfte staerker?", lambda: level_change("play")),
        ("Variante B (stop), 3 s: Wird die Vibration nach der Haelfte staerker?", lambda: level_change("stop")),
        ("Variante C (upload), 3 s: Wird die Vibration nach der Haelfte staerker?", lambda: level_change("upload")),
        ("Vibration schwillt 4 s lang an: Gleichmaessig oder ruckelig?", swell),
        ("Feder, 8 s: Lenkrad bewegen. Wird sie nach der Haelfte staerker?", spring_change),
        ("Vibration Dreieck (10 pro Sekunde, 2 s)", lambda: vibration(0x21, 100)),
        ("Vibration Saegezahn aufwaerts (10 pro Sekunde, 2 s)", lambda: vibration(0x23, 100)),
        ("Vibration Saegezahn abwaerts (10 pro Sekunde, 2 s)", lambda: vibration(0x24, 100)),
        ("Feder nur Parameter, 8 s: Wird sie staerker ohne Lenkloch?", lambda: spring_change_variant("parameters")),
        ("Feder Stop/Play, 8 s: Wird sie staerker? Lenkloch?", lambda: spring_change_variant("stop")),
        ("Feder komplett neu laden, 8 s: Wird sie staerker? Lenkloch?", lambda: spring_change_variant("upload")),
        ("Statusmitschnitt: 0.6 s vorher, 2 s Sinus, 0.8 s danach", status_test),
    ]
    only = parse_test_selection(sys.argv[2:], len(tests))    # vor jedem Zugriff aufs Lenkrad
    wheel = Wheel()
    wheel.start_up()
    print("\nVORSICHT: Das Lenkrad bewegt sich von selbst. Locker festhalten,"
          "\nFinger und Kabel weg von den Speichen. Strg+C bricht ab.\n")
    try:
        wheel.ffb_enable(True)
        wheel.ffb_gain(127)
        wheel.centring(0)
        for n, (label, run) in enumerate(tests, 1):
            if n not in only:
                continue
            if input(f"\nTest {n}/{len(tests)}: {label}\n  Enter = starten, x = ueberspringen: ").strip().lower() == "x":
                continue
            try:
                run()
                results.append((label, input("  Was hast du gespuert? ").strip() or "nichts"))
            except usb.core.USBError as e:
                print("  USB-Fehler:", e)
                results.append((label, f"USB-Fehler: {e}"))
                break  # do not start another effect after an uncertain USB state
    except (KeyboardInterrupt, EOFError):
        print("\nAbgebrochen.")
    finally:
        wheel.shutdown()
        with open("wingman_effekte_ergebnis.txt", "w", encoding="utf-8-sig") as f:
            f.writelines(f"{label}: {answer}\n" for label, answer in results)
        print("\nErgebnisse gespeichert in wingman_effekte_ergebnis.txt")


# ===================================================================== main
def register_ffb_callback(device, callback, stop_event):
    """pyvjoyffb 0.4 drops integer zero reports. Use its parser, but not its
    truthiness filter. No changes are made to installed packages or DLLs."""
    try:
        installed = version("pyvjoyffb")
    except PackageNotFoundError:
        installed = None
    if installed != "0.4":
        # Other versions have not been audited for this adapter.
        raise RuntimeError("Extended driver requires audited pyvjoyffb 0.4 "
                           "(py -m pip install pyvjoyffb==0.4)")
    sdk = device._sdk
    helper_class = sdk.FFBCallback
    if helper_class.vJoy_ffb_callback is not None:
        raise RuntimeError("Unexpected existing vJoy callback helper")
    helper = helper_class()

    def receive(packet, userdata):
        try:
            parsed, report_type, device_id = helper_class._parse_ffb_packet(packet)
            if parsed is not None and device_id in helper.callbacks:
                helper.callbacks[device_id](parsed, report_type)
        except Exception as exc:
            print("vJoy callback error; disabling force feedback:", repr(exc))
            # The callback owns no USB operations; the worker switches the forces off.
            stop_event.set()

    helper._internalcb = helper.internalcbtype(receive)
    helper_class.vJoy_ffb_callback = helper
    try:
        device.ffb_register_callback(callback)
    except Exception:
        helper_class.vJoy_ffb_callback = None
        raise
    return helper


def scale(value, in_min, in_max):
    """Map value in in_min..in_max to vJoy's 1..0x8000."""
    value = max(in_min, min(in_max, value))
    return 1 + round((value - in_min) * (VJOY_MAX - 1) / (in_max - in_min))


def main():
    if len(sys.argv) > 1 and sys.argv[1].lower() == "test":
        return test_menu()
    wheel = Wheel()
    wheel.start_up()
    try:
        j = pyvjoy.VJoyDevice(VJOY_DEVICE)
    except Exception as e:
        sys.exit(f"Could not open vJoy device {VJOY_DEVICE}: {e}\n"
                 "Is vJoy installed and device 1 enabled in 'Configure vJoy'?")

    log = FfbLog(LOG_FFB_EVENTS)
    state = FfbState(log)
    stop_event = threading.Event()       # stops force feedback only, not steering
    ffb_on = False
    worker = None
    try:
        ffb_on = j.ffb_supported()
    except Exception as e:
        print("Could not check vJoy force feedback support:", e)

    callback_helper = None
    ffb_attempted = False
    try:
        if ffb_on:
            # Register first: do not energize the wheel if callback setup fails.
            callback_helper = register_ffb_callback(j, state.packet, stop_event)
            ffb_attempted = True
            wheel.ffb_enable(True)
            wheel.ffb_gain(127)
            wheel.centring(0)
            worker = threading.Thread(target=ffb_worker,
                                      args=(wheel, state, stop_event), daemon=False)
            worker.start()
            print("Force feedback: ON (game forces are passed to the wheel).")
        else:
            print("Force feedback: OFF - vJoy device has no FFB enabled. "
                  "Tick 'Enable Effects' in Configure vJoy to use it. The wheel keeps its own centring.")

        print("Running. The wheel is now vJoy device", VJOY_DEVICE, "- press Ctrl+C to stop.")
        read_errors = 0
        last_status = None
        while True:
            try:
                p = wheel.read()
                read_errors = 0
            except usb.core.USBError as e:
                read_errors += 1
                if read_errors >= USB_RETRIES:
                    print("Wheel no longer reachable over USB:", e)
                    break
                time.sleep(USB_RETRY_SECONDS)
                continue
            if DEBUG_FFB and p and p[0] == 0x02 and p != last_status:
                print("  <-", p.hex(" "))
                last_status = p
            if not p or p[0] != 0x03 or len(p) < 7:
                continue
            steer = int.from_bytes(p[1:3], "little", signed=True)
            accel = 255 - p[3]           # 0 released .. 255 fully pressed
            brake = 255 - p[4]
            buttons = p[6] & 0x3F        # bits 01..20 -> vJoy buttons 1..6

            j.data.wAxisX = scale(steer, -2048, 2047)
            if PEDAL_MODE == "combined":
                j.data.wAxisY = scale(accel - brake, -255, 255)
                j.data.wAxisZ = VJOY_MAX // 2
            else:
                j.data.wAxisY = scale(accel, 0, 255)
                j.data.wAxisZ = scale(brake, 0, 255)
            j.data.lButtons = buttons
            j.update()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        stop_event.set()
        state.changed.set()
        if callback_helper is not None:
            callback_helper.removeCallback(VJOY_DEVICE)
        if worker is not None and worker.ident is not None:
            # One USB writer at a time: never race cleanup against the worker.
            # Transfers have finite timeouts; unplug if the USB stack hangs.
            while worker.is_alive():
                try:
                    worker.join(0.5)
                except KeyboardInterrupt:
                    print("Waiting for worker to stop; unplug wheel if necessary.")
        elif ffb_attempted:
            wheel.shutdown()             # worker never ran, so nobody else does it
        log.close()
        try:
            j.reset()
        except Exception:
            pass


if __name__ == "__main__":
    main()
