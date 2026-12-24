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
