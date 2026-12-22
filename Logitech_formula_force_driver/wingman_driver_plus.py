"""
WingMan Formula Force (USB 046D:C291) -> vJoy bridge, with force feedback.

ERWEITERTE VERSION von wingman_driver.py (Original: PhilColbert,
github.com/PhilColbert/Logitech_formula_force_driver). Neu:
  - Vibrationen (Sinus, Rechteck, Dreieck, Saegezahn), Feder und Daempfer
  - Effekte mit fester Dauer enden von selbst
  - Testmenue:  py wingman_driver_plus.py test      (Auswahl: ... test 4 9-13)
Paketformate der neuen Effekte nach dem Linux-Treiber "iforce" (iforce-ff.c,
Vojtech Pavlik / Johann Deneux, GPL-2.0-or-later).
Am echten Lenkrad bestaetigt (Testmenue, 22.12.2026): Sinus, Rechteck, Feder,
Daempfer, Vibration + konstante Kraft gleichzeitig. Eine laufende Vibration
uebernimmt neue Werte NICHT von selbst, sie muss neu gestartet werden - alle drei
Arten in Tests 9-11 klappen, ebenso die Aenderung einer laufenden Feder (Test 13).
Erster Test in einem Spiel erfolgreich (vJoy 2.2.2.0). Noch offen: Dreieck, Saegezahn.

Reads the wheel over USB (WinUSB driver installed with Zadig) and feeds a
vJoy virtual device that games can use. Constant-force effects that games
send to the vJoy device are passed on to the wheel's motor.

Requirements (Windows 11):
  1. Wheel set to WinUSB with Zadig (already done for the tests).
  2. vJoy 2.2.x (BrunnerInnovation fork) installed, device 1 configured with:
       axes X, Y, Z  |  6 buttons  |  0 POV hats
       Enable Effects ticked, with at least "Constant Force" ticked
  3. python -m pip install pyusb libusb-package pyvjoyffb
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
DEBUG_FFB = False           # print every force command sent to the wheel

# --- neu: Staerke der zusaetzlichen Effekte, 0.0 (aus) bis 1.0 (voll)
VIBRATION_STRENGTH = 0.5
SPRING_STRENGTH = 0.5
DAMPER_STRENGTH = 0.5
BASE_DAMPER = 35            # staendige Grunddaempfung gegen Pendeln um die Mitte, 0 (aus) bis 100
VIBRATION_MIN_LEVEL = 20    # schwaechste Vibration, die gesendet wird (0..127)
VIBRATION_CHANGE = "play"   # Neustart nach Aenderung: "play", "stop" oder "upload" (Tests 9, 10, 11)
RESPECT_DURATION = True     # Effekte nach ihrer vom Spiel gesetzten Dauer beenden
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
        for effect_id in range(6):
            self.stop(effect_id)


# ===================================================== game force feedback
class FfbLog:
    """Schreibt je Ereignisart die ersten 'limit' Ereignisse mit."""
    def __init__(self, limit):
        self.limit = limit
        self.count = {}
        self.f = open("wingman_ffb_log.txt", "w") if limit else None
        self.lock = threading.Lock()

    def write(self, kind, *parts):
        if not self.f:
            return
        with self.lock:
            n = self.count[kind] = self.count.get(kind, 0) + 1
            if n > self.limit:
                return
            self.f.write(f"{time.strftime('%H:%M:%S')} {kind} " + " ".join(str(p) for p in parts) + "\n")
            self.f.flush()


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
        self.loops = 1             # None = endlos

    def active(self, now):
        if not self.playing:
            return False
        if not RESPECT_DURATION or not self.seen_op or self.duration is None or self.loops is None:
            return True
        return now - self.started < self.duration * self.loops


class FfbState:
    """Collects what the game asks for; a worker thread turns it into wheel commands."""
    def __init__(self, log):
        self.lock = threading.Lock()
        self.changed = threading.Event()
        self.log = log
        self.effects = {}
        self.device_gain = 1.0
        self.enabled = True
        self.paused = False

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
                self.device_gain = data / 255.0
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
        elif ctrl == 3:                    # stop all
            for e in self.effects.values():
                e.playing = False
        elif ctrl == 4:                    # reset
            self.effects.clear()
            self.paused = False
        elif ctrl == 5:
            self.paused = True
        elif ctrl == 6:
            self.paused = False

    def _effect_packet(self, e, data, reptype):
        get = lambda name, default=0: field(data, name, default=default)
        if reptype == PT_EFFECT:
            e.kind = get("EffectType")
            e.dircomp = direction_component(data)
            g = get("Gain", 255)
            e.gain = (g / 255.0) if g else 1.0
            ms = get("Duration")
            e.duration = None if ms == 0 or ms >= 0x7FFF else ms / 1000.0
        elif reptype == PT_CONST:
            e.magnitude = get("Magnitude")
            # If this program was restarted mid-game, it missed the game's one-off
            # "start" message. Treat updates for an effect never seen start/stop as playing.
            if not e.seen_op:
                e.playing = True
        elif reptype == PT_PERIOD:
            e.period = (get("Magnitude"), get("Offset"), get("Phase"), get("Period"))
        elif reptype == PT_COND:
            if get("isY") & 0x0F == 0:     # nur die X-Achse (Lenkung)
                e.cond = (get("PosCoeff"), get("NegCoeff"), get("CenterPointOffset"),
                          get("DeadBand"), get("PosSatur"), get("NegSatur"))
        elif reptype == PT_OP:
            op = get("EffectOp")           # 1 start, 2 solo start, 3 stop
            e.seen_op = True
            if op in (1, 2):
                if op == 2:
                    for other in self.effects.values():
                        other.playing = False
                e.playing = True
                e.started = time.monotonic()
                n = get("LoopCount", 1)
                e.loops = None if n >= 255 else max(1, n)
            else:
                e.playing = False

    # ---- fuer den Worker
    def _active(self):
        if not self.enabled or self.paused:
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
        """{idx: (wave, left, (level, offset, phase, period))}, staerkste zuerst"""
        out = []
        with self.lock:
            for idx, e in self._active():
                if e.kind not in WAVES or not e.period:
                    continue
                mag, offset, phase, period = e.period
                k = e.gain * self.device_gain * clamp(VIBRATION_STRENGTH, 0.0, 1.0)
                m = clamp(mag / 10000.0, 0.0, 1.0) * k
                if m < 0.01 or period <= 0:
                    continue
                level = round(VIBRATION_MIN_LEVEL + (127 - VIBRATION_MIN_LEVEL) * m)
                left = (e.dircomp >= 0) != INVERT_FFB     # Richtung dreht nur das Vorzeichen
                out.append((level, idx, (WAVES[e.kind], left,
                            (level, round(clamp(offset / 10000.0, -1.0, 1.0) * k * 127),
                             int(phase * 256 / 36000) & 0xFF, clamp(period, 1, 0xFFFF)))))
        out.sort(key=lambda t: -t[0])
        return {idx: spec for _, idx, spec in out[:len(PERIODIC_SLOTS)]}

    def condition(self, kind, strength):
        """Staerkste aktive Feder bzw. staerkster Daempfer, in Lenkrad-Einheiten, oder None"""
        best = None
        with self.lock:
            for _, e in self._active():
                if e.kind != kind or not e.cond:
                    continue
                pos, neg, center, dead, psat, nsat = e.cond
                k = e.gain * self.device_gain * clamp(strength, 0.0, 1.0) / 100.0
                rk, lk = (clamp(round(c * k), -100, 100) for c in (pos, neg))
                if not rk and not lk:
                    continue
                # Saettigung 0 = vom Spiel nicht gesetzt -> keine Begrenzung
                sat = lambda s: clamp(round((s or 10000) * k), 1, 100)
                spec = (rk, lk, clamp(round(center / 20), -500, 500), clamp(round(dead / 10), 0, 1000),
                        sat(psat), sat(nsat))
                if best is None or abs(rk) + abs(lk) > abs(best[0]) + abs(best[1]):
                    best = spec
        return best


class ExtraEffects:
    """Haelt Vibration, Feder und Daempfer im Lenkrad auf dem Stand des Spiels."""
    def __init__(self, wheel, state, base_damper=0):
        self.wheel, self.state = wheel, state
        self.base_damper = int(clamp(base_damper, 0, 100))
        self.slot_of = {}      # Effektblock des Spiels -> Platz im Lenkrad
        self.sent = {}         # Platz-ID -> [zuletzt gesendete Werte, Zeit des letzten (Neu-)Starts]
        self.phase = {}        # Platz-ID -> (Phase 0..255, Periode in ms) beim letzten (Neu-)Start
        self.next_update = 0.0

    def _sync(self, slot, spec, start, update, due=lambda old, new, age: True):
        """spec None = aus; spec[0] = Grundtyp, spec[1] = laufend aenderbare Werte"""
        sid, now = slot[0], time.monotonic()
        old = self.sent.get(sid)
        if spec is None:
            if old:
                self.wheel.stop(sid)
                del self.sent[sid]
            return
        if old is None or old[0] is None or old[0][0] != spec[0]:
            self.sent[sid] = [None, now]          # bei USB-Fehler naechstes Mal neu starten
            start()
            self.sent[sid] = [spec, now]
            return
        age = now - old[1]
        if (old[0][1] != spec[1] and due(old[0][1], spec[1], age)) or age > REFRESH_SECONDS:
            update()
            self.sent[sid] = [spec, now]

    @staticmethod
    def _vibration_due(old, new, age):
        """Jede Aenderung startet die Schwingung neu - deshalb nicht oefter als noetig:
        Aenderungen ab 2 Stufen nach 0,1 s, kleinere erst nach 0,25 s.
        (Mit Schwelle 4 war ein Anschwellen am Lenkrad als Stufen spuerbar.)"""
        big = (abs(new[0] - old[0]) >= 2 or abs(new[1] - old[1]) >= 2
               or abs(new[3] - old[3]) > 0.05 * old[3])
        return age >= (0.1 if big else 0.25)

    def _start_vibration(self, slot, wave, left, params):
        self.phase[slot[0]] = (params[2], params[3])
        self.wheel.start_periodic(slot, wave, left, params)

    def _change_vibration(self, slot, wave, left, params):
        """Neustart dort, wo die Schwingung gerade steht, damit es keinen Sprung gibt."""
        level, offset, _, period = params
        phase0, old_period = self.phase[slot[0]]
        elapsed_ms = (time.monotonic() - self.sent[slot[0]][1]) * 1000.0
        phase = int(phase0 + 256 * elapsed_ms / old_period) & 0xFF
        self.wheel.change_periodic(slot, wave, left, (level, offset, phase, period))
        self.phase[slot[0]] = (phase, period)

    def step(self):
        now = time.monotonic()
        if now < self.next_update:
            return
        self.next_update = now + UPDATE_SECONDS
        w = self.wheel
        wanted = self.state.periodics()
        for idx in [i for i in self.slot_of if i not in wanted]:
            slot = self.slot_of[idx]
            self._sync(slot, None, None, None)
            del self.slot_of[idx]
        for idx, (wave, left, params) in wanted.items():
            if idx not in self.slot_of:
                self.slot_of[idx] = next(s for s in PERIODIC_SLOTS if s not in self.slot_of.values())
            slot = self.slot_of[idx]
            self._sync(slot, ((wave, left), params),
                       lambda: self._start_vibration(slot, wave, left, params),
                       lambda: self._change_vibration(slot, wave, left, params),
                       self._vibration_due)
        for slot, et, kind, strength in ((SPRING_SLOT, ET_SPRING, 0x40, SPRING_STRENGTH),
                                         (DAMPER_SLOT, ET_DAMPER, 0x41, DAMPER_STRENGTH)):
            params = self.state.condition(et, strength)
            if et == ET_DAMPER and self.base_damper:
                base = self.base_damper
                # Grunddaempfung gilt immer; ein staerkerer Daempfer des Spiels hat Vorrang
                if params is None or min(params[0], params[1]) < base:
                    params = (base, base, 0, 0, base, base)
            self._sync(slot, (kind, params) if params else None,
                       lambda: w.start_condition(slot, kind, params),
                       lambda: w.change_condition(slot, params))


def ffb_worker(wheel, state, stop_event):
    playing = False
    last_left = None
    last_level = None
    last_play = 0.0
    extra = ExtraEffects(wheel, state, BASE_DAMPER)
    while not stop_event.is_set():
        state.changed.wait(UPDATE_SECONDS)
        state.changed.clear()
        f = state.force()
        if INVERT_FFB:
            f = -f
        try:
            if abs(f) < FFB_DEADBAND:
                if playing:
                    wheel.stop()
                    playing = False
            else:
                left = f > 0
                level = round(FFB_MIN_LEVEL + (127 - FFB_MIN_LEVEL) * abs(f))
                now = time.time()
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
        except Exception as e:
            print("Error sending force to the wheel:", repr(e))
        time.sleep(0.02)                       # at most ~50 updates a second


# ================================================================ Testmenue
def test_menu():
    """Loest die neuen Effekte einzeln aus - ohne Spiel und ohne vJoy."""
    global DEBUG_FFB
    DEBUG_FFB = True
    wheel = Wheel()
    wheel.start_up()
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
    ]
    print("\nVORSICHT: Das Lenkrad bewegt sich von selbst. Locker festhalten,"
          "\nFinger und Kabel weg von den Speichen. Strg+C bricht ab.\n")
    try:
        wheel.ffb_enable(True)
        wheel.ffb_gain(127)
        wheel.centring(0)
        only = set()
        for arg in sys.argv[2:]:                  # z. B. "4 9-13"
            first, _, last = arg.partition("-")
            only.update(range(int(first), int(last or first) + 1))
        for n, (label, run) in enumerate(tests, 1):
            if only and n not in only:
                continue
            if input(f"\nTest {n}/{len(tests)}: {label}\n  Enter = starten, x = ueberspringen: ").strip().lower() == "x":
                continue
            try:
                run()
                results.append((label, input("  Was hast du gespuert? ").strip() or "nichts"))
            except usb.core.USBError as e:
                print("  USB-Fehler:", e)
                results.append((label, f"USB-Fehler: {e}"))
    except (KeyboardInterrupt, EOFError):
        print("\nAbgebrochen.")
    finally:
        try:
            wheel.stop_all()
            wheel.ffb_enable(False)
        except Exception as e:
            print("Konnte die Kraefte nicht abschalten:", e, "- Lenkrad ausstecken.")
        with open("wingman_effekte_ergebnis.txt", "w", encoding="utf-8-sig") as f:
            f.writelines(f"{label}: {answer}\n" for label, answer in results)
        print("\nErgebnisse gespeichert in wingman_effekte_ergebnis.txt")


# ===================================================================== main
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
    stop_event = threading.Event()
    ffb_on = False
    worker = None
    try:
        ffb_on = j.ffb_supported()
    except Exception as e:
        print("Could not check vJoy force feedback support:", e)

    if ffb_on:
        wheel.ffb_enable(True)
        wheel.ffb_gain(127)
        wheel.centring(CENTRING_STRENGTH)
        j.ffb_register_callback(state.packet)
        worker = threading.Thread(target=ffb_worker, args=(wheel, state, stop_event), daemon=True)
        worker.start()
        print("Force feedback: ON (game forces are passed to the wheel).")
    else:
        print("Force feedback: OFF - vJoy device has no FFB enabled. "
              "Tick 'Enable Effects' in Configure vJoy to use it. The wheel keeps its own centring.")

    print("Running. The wheel is now vJoy device", VJOY_DEVICE, "- press Ctrl+C to stop.")
    try:
        while True:
            p = wheel.read()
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
        if worker:
            worker.join(3)               # erst danach abschalten, sonst startet er Effekte neu
        try:
            wheel.stop_all()
            wheel.centring(0)
            wheel.ffb_enable(False)      # wheel goes back to its own built-in centring
        except Exception as e:
            print("Could not turn force feedback off:", e, "- unplug the wheel to be sure.")
        try:
            j.reset()
        except Exception:
            pass


if __name__ == "__main__":
    main()
