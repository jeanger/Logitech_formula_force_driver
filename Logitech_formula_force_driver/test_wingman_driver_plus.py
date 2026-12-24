"""Offline regression tests; never open a real USB device or vJoy DLL."""
import importlib.util
import pathlib
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch

def load_driver():
    path = pathlib.Path(__file__).with_name("wingman_driver_plus.py")
    usb = types.ModuleType("usb")
    usb.core = types.ModuleType("usb.core")
    usb.util = types.ModuleType("usb.util")
    usb.core.USBError = type("USBError", (Exception,), {})
    usb.core.USBTimeoutError = type("USBTimeoutError", (usb.core.USBError,), {})
    stubs = {"usb": usb, "usb.core": usb.core, "usb.util": usb.util,
             "libusb_package": types.ModuleType("libusb_package"),
             "pyvjoy": types.ModuleType("pyvjoy")}
    spec = importlib.util.spec_from_file_location("driver_under_test", path)
    driver = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(driver)
    return driver

d = load_driver()

def effect(s, kind=1, gain=255, duration=1000, direction=8192, idx=1):
    s.packet(dict(EffectBlockIndex=idx, EffectType=kind, Gain=gain,
                  Duration=duration, DirX=direction, Polar=1), d.PT_EFFECT)

def const(s, mag=10000, idx=1):
    s.packet(dict(EffectBlockIndex=idx, Magnitude=mag), d.PT_CONST)

def op(s, cmd=1, idx=1, loops=1):
    s.packet(dict(EffectBlockIndex=idx, EffectOp=cmd, LoopCount=loops), d.PT_OP)

def periodic(s, phase=0, idx=1):
    s.packet(dict(EffectBlockIndex=idx, Magnitude=5000, Offset=0,
                  Phase=phase, Period=60), d.PT_PERIOD)

def condition(s, psat=10000, nsat=10000, idx=1):
    s.packet(dict(EffectBlockIndex=idx, isY=0, PosCoeff=5000,
                  NegCoeff=5000, CenterPointOffset=0, DeadBand=0,
                  PosSatur=psat, NegSatur=nsat), d.PT_COND)

class Regression(unittest.TestCase):
    def setUp(self):
        self.s = d.FfbState(d.FfbLog(0))

    def test_zero_effect_gain(self):
        effect(self.s, gain=0)
        const(self.s)
        op(self.s)
        self.assertEqual(self.s.force(), 0)

    def test_global_zero_gain(self):
        effect(self.s)
        const(self.s)
        op(self.s)
        self.assertAlmostEqual(self.s.force(), 1)
        self.s.packet(0, d.PT_GAIN)
        self.assertEqual(self.s.force(), 0)
        self.assertFalse(self.s.actuators_active())

    def test_parameter_update_not_start(self):
        effect(self.s)
        const(self.s)
        self.assertEqual(self.s.force(), 0)
        op(self.s)
        self.assertAlmostEqual(self.s.force(), 1)

    def test_no_resurrection_after_stop_all(self):
        self.s.allow_implicit_start = True
        effect(self.s)
        const(self.s)
        self.assertAlmostEqual(self.s.force(), 1)
        self.s.packet(3, d.PT_CTRL)
        const(self.s)
        self.assertEqual(self.s.force(), 0)
        const(self.s, idx=2)
        self.assertEqual(self.s.force(), 0)

    def test_pause_resume_excludes_pause_time(self):
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s)
            const(self.s)
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.4):
            self.s.packet(5, d.PT_CTRL)
        with patch.object(d.time, "monotonic", return_value=20.0):
            self.s.packet(6, d.PT_CTRL)
            self.assertAlmostEqual(self.s.force(), 1)
        with patch.object(d.time, "monotonic", return_value=20.7):
            self.assertEqual(self.s.force(), 0)

    def test_expired_effect_cannot_be_revived_by_duration_update(self):
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s, duration=100)
            const(self.s)
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.2):
            self.assertEqual(self.s.force(), 0)
            effect(self.s, duration=1000)
            self.assertEqual(self.s.force(), 0)
            op(self.s)
            self.assertAlmostEqual(self.s.force(), 1)

    def test_duration_update_after_expiry_without_worker_poll(self):
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s, duration=100)
            const(self.s)
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.2):
            effect(self.s, duration=0)
            self.assertEqual(self.s.force(), 0)

    def test_duration_update_while_paused(self):
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s, duration=1000)
            const(self.s)
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.4):
            self.s.packet(5, d.PT_CTRL)
        with patch.object(d.time, "monotonic", return_value=20.0):
            effect(self.s, duration=2000)
            self.s.packet(6, d.PT_CTRL)
            self.assertAlmostEqual(self.s.force(), 1)
        with patch.object(d.time, "monotonic", return_value=21.7):
            self.assertEqual(self.s.force(), 0)

    def test_duration_shortening_ends_effect_immediately(self):
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s, duration=2000)
            const(self.s)
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.5):
            effect(self.s, duration=100)
            effect(self.s, duration=2000)
            self.assertEqual(self.s.force(), 0)

    def test_duration_45_seconds(self):
        effect(self.s, duration=45000)
        self.assertEqual(self.s.effects[1].duration, 45)

    def test_disable_stops_base_damper_and_centring(self):
        wheel = Mock()
        x = d.ExtraEffects(wheel, self.s, 35, manage_centring=True)
        x.step()
        wheel.start_condition.assert_called_once()
        self.s.packet(2, d.PT_CTRL)
        x.next_update = 0
        x.step()
        wheel.stop.assert_called_with(d.DAMPER_SLOT[0])
        wheel.centring.assert_called_with(0)

    def test_disabled_does_not_start_base_damping(self):
        wheel = Mock()
        self.s.packet(2, d.PT_CTRL)
        d.ExtraEffects(wheel, self.s, 35, manage_centring=True).step()
        wheel.start_condition.assert_not_called()
        wheel.centring.assert_called_once_with(0)

    def test_zero_saturation(self):
        effect(self.s, kind=d.ET_SPRING)
        condition(self.s, psat=0, nsat=0)
        op(self.s)
        self.assertIsNone(self.s.condition(d.ET_SPRING, 1))

    def test_one_side_saturation_zero(self):
        effect(self.s, kind=d.ET_SPRING)
        condition(self.s, psat=0)
        op(self.s)
        spec = self.s.condition(d.ET_SPRING, 1)
        self.assertEqual((spec[0], spec[4]), (0, 0))

    def test_zero_direction_periodic(self):
        effect(self.s, kind=4, direction=0)
        periodic(self.s)
        op(self.s)
        self.assertEqual(self.s.periodics(), {})

    def test_explicit_phase_change(self):
        wheel = Mock()
        x = d.ExtraEffects(wheel, self.s)
        effect(self.s, kind=4, duration=0)
        periodic(self.s)
        op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.0):
            x.step()
        periodic(self.s, phase=9000)
        with patch.object(d.time, "monotonic", return_value=10.3):
            x.step()
        self.assertEqual(wheel.change_periodic.call_args.args[3][2], 64)

    def test_periodic_explicit_restart_with_unchanged_parameters(self):
        wheel = Mock()
        x = d.ExtraEffects(wheel, self.s)
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s, kind=4, duration=0)
            periodic(self.s, phase=9000)
            op(self.s)
            x.step()
        with patch.object(d.time, "monotonic", return_value=10.2):
            periodic(self.s, phase=9000)
            x.step()
            self.assertEqual(wheel.start_periodic.call_count, 1)
            wheel.change_periodic.assert_not_called()
        with patch.object(d.time, "monotonic", return_value=10.21):
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.3):
            x.step()
        self.assertEqual(wheel.start_periodic.call_count, 2)
        self.assertEqual(wheel.start_periodic.call_args.args[3][2], 64)
        wheel.stop.assert_called_once_with(d.PERIODIC_SLOTS[0][0])

    def test_periodic_free_and_reuse_between_worker_ticks(self):
        wheel = Mock()
        x = d.ExtraEffects(wheel, self.s)
        with patch.object(d.time, "monotonic", return_value=10.0):
            effect(self.s, kind=4, duration=0)
            periodic(self.s)
            op(self.s)
            x.step()
            self.s.packet(1, d.PT_FREE)
            effect(self.s, kind=4, duration=0)
            periodic(self.s)
            op(self.s)
        with patch.object(d.time, "monotonic", return_value=10.1):
            x.step()
        self.assertEqual(wheel.start_periodic.call_count, 2)

    def test_unexpected_worker_error_is_not_retried(self):
        effect(self.s, duration=0)
        const(self.s)
        op(self.s)
        wheel = Mock()
        wheel.upload_push.side_effect = ValueError("invalid packet")
        stop = threading.Event()
        with self.assertRaises(ValueError):
            d.ffb_worker(wheel, self.s, stop)
        wheel.upload_push.assert_called_once()
        self.assertTrue(stop.is_set())
        wheel.shutdown.assert_called_once()

    def test_shutdown_continues_after_usb_error(self):
        w = object.__new__(d.Wheel)
        w.stop = Mock(side_effect=[OSError("USB"), None, None, None, None, None])
        w.ffb_enable = Mock()
        w.centring = Mock()
        self.assertFalse(w.shutdown())
        self.assertEqual(w.stop.call_count, 6)
        w.centring.assert_called_once_with(0)
        self.assertEqual(w.ffb_enable.call_count, 2)

    def test_worker_stops_on_usb_error(self):
        effect(self.s)
        const(self.s)
        op(self.s)
        w = Mock()
        w.upload_push.side_effect = OSError("USB")
        stop = threading.Event()
        th = threading.Thread(target=d.ffb_worker, args=(w,self.s,stop), daemon=True)
        th.start()
        th.join(1)
        self.assertFalse(th.is_alive())
        self.assertTrue(stop.is_set())
        self.assertEqual(w.upload_push.call_count, d.USB_RETRIES)
        w.shutdown.assert_called_once()

    def run_worker(self, w, seconds=0.3):
        stop = threading.Event()
        th = threading.Thread(target=d.ffb_worker, args=(w, self.s, stop), daemon=True)
        th.start()
        th.join(seconds)
        alive = th.is_alive()
        stop.set()
        th.join(2)
        self.assertFalse(th.is_alive())
        return alive

    def test_worker_survives_single_usb_error(self):
        effect(self.s, duration=0)
        const(self.s)
        op(self.s)
        w = Mock()
        w.upload_push.side_effect = [OSError("USB")] + [None] * 50
        self.assertTrue(self.run_worker(w))
        self.assertEqual(w.upload_push.call_count, 2)
        w.play.assert_called_with()

    def test_push_is_stopped_if_error_hits_the_stop(self):
        effect(self.s, duration=100)
        const(self.s)
        op(self.s)
        w = Mock()
        w.stop.side_effect = [OSError("USB")] + [None] * 50
        self.assertTrue(self.run_worker(w, 0.5))
        self.assertGreaterEqual(w.stop.call_count, 2)

    def test_reset_enables_actuators(self):
        self.s.packet(2, d.PT_CTRL)
        self.s.packet(4, d.PT_CTRL)
        effect(self.s)
        const(self.s)
        op(self.s)
        self.assertTrue(self.s.actuators_active())
        self.assertAlmostEqual(self.s.force(), 1)

    def run_main(self, wheel, j):
        with patch.object(d, "Wheel", return_value=wheel), \
             patch.object(d.pyvjoy, "VJoyDevice", return_value=j, create=True), \
             patch.object(d, "register_ffb_callback", return_value=Mock()), \
             patch.object(d, "LOG_FFB_EVENTS", 0), patch.object(sys, "argv", ["driver"]):
            d.main()

    def test_steering_continues_without_force_feedback(self):
        wheel, j = Mock(), Mock()
        wheel.start_condition.side_effect = OSError("USB")      # every force command fails
        def reports():
            while not wheel.shutdown.called:                    # wait until FFB has given up
                d.time.sleep(0.01)
                yield None
            for _ in range(3):
                yield bytes([3, 0, 0, 255, 255, 0, 0])
            raise KeyboardInterrupt
        wheel.read.side_effect = reports()
        self.run_main(wheel, j)
        self.assertEqual(j.update.call_count, 3)
        wheel.shutdown.assert_called_once()

    def test_debug_logs_status_transitions_without_forwarding_as_input(self):
        wheel, j = Mock(), Mock()
        report = bytes([3, 0, 0, 255, 255, 0, 0])
        wheel.read.side_effect = [bytes.fromhex("02 07 80"),
                                  bytes.fromhex("02 07 80"),
                                  bytes.fromhex("02 07 00"), report,
                                  KeyboardInterrupt]
        with patch.object(d, "DEBUG_FFB", True), patch("builtins.print") as output:
            self.run_main(wheel, j)
        status_calls = [c.args for c in output.call_args_list if c.args and c.args[0] == "  <-"]
        self.assertEqual(status_calls, [("  <-", "02 07 80"), ("  <-", "02 07 00")])
        self.assertEqual(j.update.call_count, 1)

    def test_read_error_is_retried(self):
        wheel, j = Mock(), Mock()
        report = bytes([3, 0, 0, 255, 255, 0, 0])
        wheel.read.side_effect = [d.usb.core.USBError("x"), report, d.usb.core.USBError("x"),
                                  report, KeyboardInterrupt]
        self.run_main(wheel, j)
        self.assertEqual(j.update.call_count, 2)

    def test_unplugged_wheel_ends_driver(self):
        wheel, j = Mock(), Mock()
        wheel.read.side_effect = d.usb.core.USBError("gone")
        self.run_main(wheel, j)
        self.assertEqual(wheel.read.call_count, d.USB_RETRIES)
        wheel.shutdown.assert_called_once()

    def test_callback_delivers_zero_report(self):
        class Helper:
            vJoy_ffb_callback = None
            internalcbtype = staticmethod(lambda func: func)
            def __init__(self): self.callbacks = {}
            @staticmethod
            def _parse_ffb_packet(packet): return (0, d.PT_GAIN, 1)
        class Device:
            _sdk = types.SimpleNamespace(FFBCallback=Helper)
            def ffb_register_callback(self, callback):
                Helper.vJoy_ffb_callback.callbacks[1] = callback
        with patch.object(d, "version", return_value="0.4"):
            h = d.register_ffb_callback(Device(), self.s.packet, threading.Event())
            h._internalcb(None,None)
        self.assertEqual(self.s.device_gain, 0)

    def test_startup_error_still_shuts_down(self):
        wheel = Mock()
        wheel.ffb_gain.side_effect = OSError("USB")
        j = Mock()
        helper = Mock()
        with patch.object(d, "Wheel", return_value=wheel), \
             patch.object(d.pyvjoy, "VJoyDevice", return_value=j, create=True), \
             patch.object(d, "register_ffb_callback", return_value=helper), \
             patch.object(d, "LOG_FFB_EVENTS", 0), patch.object(sys, "argv", ["driver"]):
            with self.assertRaises(OSError):
                d.main()
        wheel.shutdown.assert_called_once()
        helper.removeCallback.assert_called_once_with(d.VJOY_DEVICE)

class ConditionTests(unittest.TestCase):
    """Spring/damper throttling and base damping."""
    def setUp(self):
        self.s = d.FfbState(d.FfbLog(0))
        self.wheel = Mock()
        self.clock = 10.0
        p = patch.object(d.time, "monotonic", side_effect=lambda: self.clock)
        p.start()
        self.addCleanup(p.stop)

    def cond(self, pos, neg, psat=10000, nsat=10000, dead=0, center=0, idx=1):
        self.s.packet(dict(EffectBlockIndex=idx, isY=0, PosCoeff=pos, NegCoeff=neg,
                           CenterPointOffset=center, DeadBand=dead,
                           PosSatur=psat, NegSatur=nsat), d.PT_COND)

    def start(self, kind, base=0, **kw):
        effect(self.s, kind=kind, duration=0)
        self.cond(**kw)
        op(self.s)
        x = d.ExtraEffects(self.wheel, self.s, base)
        x.step()
        return x

    def step(self, x, clock):
        self.clock = clock
        x.next_update = 0
        x.step()

    def damper(self, **kw):
        self.start(d.ET_DAMPER, base=35, **kw)
        return self.wheel.start_condition.call_args.args[2]

    def ramp(self):
        """Spring coefficient changes every 10 ms for one second."""
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        for n in range(1, 101):
            self.clock = 10.0 + n / 100
            self.cond(4000 + 50 * n, 4000 + 50 * n)
            x.step()
        return self.wheel.change_condition.call_count

    def test_spring_ramp_is_throttled(self):
        self.assertLessEqual(self.ramp(), 2)

    def test_throttle_can_be_switched_off(self):
        with patch.object(d, "CONDITION_CHANGE_SECONDS", 0):
            self.assertGreater(self.ramp(), 5)

    def test_big_change_waits_then_uses_latest_value(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        self.cond(8000, 8000)
        self.step(x, 10.1)
        self.wheel.change_condition.assert_not_called()
        self.cond(10000, 10000)
        self.step(x, 10.6)
        self.wheel.change_condition.assert_called_once_with(d.SPRING_SLOT, (50, 50, 0, 0, 50, 50))

    def test_small_change_comes_with_refresh(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        self.cond(4400, 4400)
        self.step(x, 12.0)
        self.wheel.change_condition.assert_not_called()
        self.step(x, 10.1 + d.REFRESH_SECONDS)
        self.wheel.change_condition.assert_called_once_with(d.SPRING_SLOT, (22, 22, 0, 0, 50, 50))

    def test_spring_stop_and_zero_gain_are_not_delayed(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        op(self.s, cmd=3)
        self.step(x, 10.06)
        self.wheel.stop.assert_called_once_with(d.SPRING_SLOT[0])
        op(self.s)
        self.step(x, 10.12)
        self.assertEqual(self.wheel.start_condition.call_count, 2)
        self.s.packet(0, d.PT_GAIN)
        self.step(x, 10.18)
        self.assertEqual(self.wheel.stop.call_count, 2)

    def test_base_damper_survives_low_saturation(self):
        self.assertEqual(self.damper(pos=10000, neg=10000, psat=1000, nsat=1000),
                         (35, 35, 0, 0, 35, 35))

    def test_base_damper_is_applied_per_side(self):
        self.assertEqual(self.damper(pos=10000, neg=2000), (50, 35, 0, 0, 50, 35))

    def test_strong_game_damper_is_unchanged(self):
        self.assertEqual(self.damper(pos=10000, neg=10000, dead=8000, center=2000),
                         (50, 50, 100, 800, 50, 50))

    def test_one_sided_damper_with_deadband_or_centre_gives_base_only(self):
        # Never the game's strength without the deadband/centre that belongs to it.
        for name, kw in (("deadband", dict(dead=8000)), ("centre", dict(center=2000)),
                         ("both", dict(dead=8000, center=-2000))):
            for pos, neg in ((10000, 2000), (2000, 10000)):
                with self.subTest(name, pos=pos):
                    self.wheel.reset_mock()
                    self.s.packet(4, d.PT_CTRL)
                    self.assertEqual(self.damper(pos=pos, neg=neg, **kw), self.BASE)

    # --- lifecycle: beginning and end of an effect are never throttled
    BASE = (35, 35, 0, 0, 35, 35)
    GAME = (50, 50, 0, 0, 50, 50)

    def begin(self, kind, pos, idx=1, duration=0, sat=10000):
        effect(self.s, kind=kind, duration=duration, idx=idx)
        self.cond(pos, pos, sat, sat, idx=idx)
        op(self.s, idx=idx)

    def base_running(self):
        """Base damping has just been sent, so any throttle would still be closed."""
        x = d.ExtraEffects(self.wheel, self.s, 35)
        x.step()
        return x

    def sent(self):
        """Damper/spring parameters changed since the last call."""
        out = [c.args[1] for c in self.wheel.change_condition.call_args_list]
        self.wheel.change_condition.reset_mock()
        return out

    def test_game_damper_starts_and_ends_at_once_with_base_damping(self):
        endings = {
            "stop": lambda: op(self.s, cmd=3),
            "stop all": lambda: self.s.packet(3, d.PT_CTRL),
            "free": lambda: self.s.packet(1, d.PT_FREE),
            "reset": lambda: self.s.packet(4, d.PT_CTRL),
            "effect gain 0": lambda: effect(self.s, kind=d.ET_DAMPER, gain=0, duration=0),
            "solo start of another effect": lambda: op(self.s, cmd=2, idx=2),
        }
        for name, end in endings.items():
            with self.subTest(name):
                self.wheel.reset_mock()
                self.s = d.FfbState(d.FfbLog(0))
                self.clock = 10.0
                x = self.base_running()
                self.begin(d.ET_DAMPER, 10000)
                self.step(x, 10.05)
                self.assertEqual(self.sent(), [self.GAME])
                end()
                self.step(x, 10.10)
                self.assertEqual(self.sent(), [self.BASE])

    def test_end_of_damper_close_to_base_is_not_left_to_the_refresh(self):
        x = self.base_running()
        self.begin(d.ET_DAMPER, 7600, sat=7600)
        self.step(x, 10.05)
        self.assertEqual(self.sent(), [(38, 38, 0, 0, 38, 38)])
        op(self.s, cmd=3)
        self.step(x, 10.10)
        self.assertEqual(self.sent(), [self.BASE])

    def test_250_ms_damper_is_played_and_ends_on_time(self):
        x = self.base_running()
        timeline = []
        for n in range(1, 101):
            self.clock = 10.0 + n / 100
            if n == 10:
                self.begin(d.ET_DAMPER, 10000, duration=250)
            x.step()
            timeline += [(n, p) for p in self.sent()]
        self.assertEqual([p for _, p in timeline], [self.GAME, self.BASE])
        self.assertLessEqual(timeline[0][0], 10 + 6)           # one 50 ms worker tick
        self.assertLessEqual(timeline[1][0], 10 + 25 + 6)

    def test_new_run_between_two_worker_ticks(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        op(self.s, cmd=3)
        self.begin(d.ET_SPRING, 8000)
        self.step(x, 10.05)
        self.assertEqual(self.sent(), [(40, 40, 0, 0, 50, 50)])

    def test_new_run_after_unpolled_expiry(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        effect(self.s, kind=d.ET_SPRING, duration=20)
        self.clock = 10.04
        self.begin(d.ET_SPRING, 8000)
        self.step(x, 10.05)
        self.assertEqual(self.sent(), [(40, 40, 0, 0, 50, 50)])

    def test_remaining_effect_takes_over_at_once(self):
        x = self.start(d.ET_SPRING, pos=8000, neg=8000)
        self.begin(d.ET_SPRING, 4000, idx=2)
        self.step(x, 10.05)
        self.assertEqual(self.sent(), [])                      # weaker one changes nothing
        op(self.s, cmd=3, idx=1)
        self.step(x, 10.10)
        self.assertEqual(self.sent(), [(20, 20, 0, 0, 50, 50)])

    # --- ordinary parameter changes stay throttled
    def test_start_on_running_effect_is_a_parameter_change(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        for n in range(1, 9):
            self.cond(4000 + 500 * n, 4000 + 500 * n)
            op(self.s)
            self.step(x, 10.0 + 0.05 * n)
        self.assertEqual(self.sent(), [])
        self.step(x, 10.51)
        self.assertEqual(self.sent(), [(40, 40, 0, 0, 50, 50)])

    def test_change_of_strongest_running_effect_is_a_parameter_change(self):
        x = self.start(d.ET_SPRING, pos=4000, neg=4000)
        self.begin(d.ET_SPRING, 3000, idx=2)
        self.step(x, 10.05)
        self.cond(8000, 8000, idx=2)
        self.step(x, 10.10)
        self.assertEqual(self.sent(), [])
        self.step(x, 10.51)
        self.assertEqual(self.sent(), [(40, 40, 0, 0, 50, 50)])

    def test_spring_sign_change_is_immediate(self):
        for new, want in (((-4000, -4000), (-20, -20)), ((-4000, 4000), (-20, 20)),
                          ((4000, -400), (20, -2)), ((0, 4000), (0, 20))):
            with self.subTest(new=new):
                self.wheel.reset_mock()
                self.s.packet(4, d.PT_CTRL)
                self.clock = 10.0
                x = self.start(d.ET_SPRING, pos=4000, neg=4000)
                self.cond(*new)
                self.step(x, 10.05)
                self.assertEqual([p[:2] for p in self.sent()], [want])

    def test_small_spring_sign_change_is_immediate(self):
        x = self.start(d.ET_SPRING, pos=400, neg=400)
        self.cond(-400, -400)
        self.step(x, 10.05)
        self.assertEqual([p[:2] for p in self.sent()], [(-2, -2)])


class TestSelectionTests(unittest.TestCase):
    def test_valid_selection(self):
        self.assertEqual(d.parse_test_selection(["4", "9-13"], 20), {4, 9, 10, 11, 12, 13})
        self.assertEqual(d.parse_test_selection([], 20), set(range(1, 21)))

    def test_invalid_selection_never_touches_the_wheel(self):
        for arg in ("16-14", "0", "21", "18-25", "abc", "4-", "-4"):
            with self.subTest(arg=arg), patch.object(d, "Wheel") as wheel, \
                 patch.object(d, "DEBUG_FFB", False), \
                 patch.object(sys, "argv", ["driver", "test", arg]):
                with self.assertRaises(SystemExit) as caught:
                    d.test_menu()
                self.assertIn(arg, str(caught.exception))
                wheel.assert_not_called()


class HardwareMenuTests(unittest.TestCase):
    """The added diagnostic paths are tested with mock wheel calls only."""
    def run_menu(self, selection, wheel, clock=None):
        from unittest.mock import mock_open
        answers = iter(["", "observed"] * 20)
        files = mock_open()
        clock = clock or (lambda: 0.0)
        with patch.object(d, "Wheel", return_value=wheel), \
             patch.object(d, "DEBUG_FFB", False), \
             patch.object(d.time, "sleep"), \
             patch.object(d.time, "monotonic", side_effect=clock), \
             patch.object(sys, "argv", ["driver", "test", selection]), \
             patch("builtins.input", side_effect=lambda *a: next(answers)), \
             patch("builtins.open", files), patch("builtins.print"):
            d.test_menu()
        wheel.shutdown.assert_called_once()
        return files

    def test_waveform_codes_and_levels(self):
        wheel = Mock()
        self.run_menu("14-16", wheel)
        args = [c.args for c in wheel.start_periodic.call_args_list]
        self.assertEqual(args, [(d.PERIODIC_SLOTS[0], code, True, (45, 0, 0, 100))
                                for code in (0x21, 0x23, 0x24)])
        self.assertEqual(wheel.stop.call_count, 3)

    def test_spring_parameter_only_does_not_replay(self):
        wheel = Mock()
        self.run_menu("17", wheel)
        wheel.start_condition.assert_called_once_with(d.SPRING_SLOT, 0x40, (20, 20, 0, 0, 20, 20))
        wheel.set_condition.assert_called_once_with(d.SPRING_SLOT, 80, 80, 0, 0, 80, 80)
        wheel.play.assert_not_called()
        wheel.change_condition.assert_not_called()
        wheel.stop.assert_called_once_with(d.SPRING_SLOT[0])

    def test_spring_stop_play(self):
        wheel = Mock()
        self.run_menu("18", wheel)
        wheel.set_condition.assert_called_once_with(d.SPRING_SLOT, 80, 80, 0, 0, 80, 80)
        wheel.play.assert_called_once_with(d.SPRING_SLOT[0])
        self.assertEqual(wheel.stop.call_count, 2)
        names = [c[0] for c in wheel.method_calls]
        self.assertLess(names.index("set_condition"), names.index("stop"))
        self.assertLess(names.index("stop"), names.index("play"))

    def test_spring_upload(self):
        wheel = Mock()
        self.run_menu("19", wheel)
        self.assertEqual([c.args[2] for c in wheel.start_condition.call_args_list],
                         [(20, 20, 0, 0, 20, 20), (80, 80, 0, 0, 80, 80)])
        wheel.stop.assert_called_once_with(d.SPRING_SLOT[0])

    def test_status_capture_has_before_during_after(self):
        import itertools
        wheel = Mock()
        ticks = itertools.count()
        def report():
            return bytes.fromhex("02 07 81 00" if wheel.start_periodic.called and not wheel.stop.called
                                 else "02 07 01 00")
        wheel.read.side_effect = report
        files = self.run_menu("20", wheel, lambda: next(ticks) * 0.05)
        wheel.start_periodic.assert_called_once_with(d.PERIODIC_SLOTS[0], 0x22, True, (35, 0, 0, 200))
        wheel.stop.assert_called_once_with(d.PERIODIC_SLOTS[0][0])
        files.assert_any_call("wingman_status_test.txt", "w", encoding="utf-8-sig")
        log = "".join(c.args[0] for c in files().write.call_args_list)
        self.assertIn("before 02 07 01 00", log)
        self.assertIn("during 02 07 81 00", log)
        self.assertIn("after 02 07 01 00", log)

    def test_status_capture_stops_effect_after_read_failure(self):
        import itertools
        wheel = Mock()
        ticks = itertools.count()
        def report():
            if wheel.start_periodic.called:
                raise d.usb.core.USBError("simulated failure")
            return bytes.fromhex("02 07 01 00")
        wheel.read.side_effect = report
        self.run_menu("20", wheel, lambda: next(ticks) * 0.05)
        wheel.stop.assert_called_once_with(d.PERIODIC_SLOTS[0][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
