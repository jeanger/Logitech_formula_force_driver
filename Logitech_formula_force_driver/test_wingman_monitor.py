"""Offline regression tests for raw packet monitoring (no USB or vJoy)."""
import unittest
from wingman_monitor import PacketTracker, describe_status


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.tracker = PacketTracker()

    def test_play_stop_transition_is_not_suppressed(self):
        self.assertEqual(self.tracker.observe(bytes.fromhex("02 07 80")), "")
        self.assertIsNotNone(self.tracker.observe(bytes.fromhex("02 07 00")))
        self.assertIsNone(self.tracker.observe(bytes.fromhex("02 07 00")))

    def test_effect_number_change_is_not_suppressed(self):
        self.tracker.observe(bytes.fromhex("02 07 80"))
        self.assertIsNotNone(self.tracker.observe(bytes.fromhex("02 07 81")))

    def test_flags_are_not_suppressed(self):
        self.tracker.observe(bytes.fromhex("02 03 00"))
        self.assertIsNotNone(self.tracker.observe(bytes.fromhex("02 04 00")))

    def test_all_shows_duplicates(self):
        packet = bytes.fromhex("02 07 80")
        self.tracker.observe(packet)
        self.assertIsNotNone(self.tracker.observe(packet, show_all=True))

    def test_tracking_separate_packet_types(self):
        status = bytes.fromhex("02 07 80")
        self.tracker.observe(status)
        self.tracker.observe(bytes.fromhex("03 00 00 ff ff 00 00 f0"))
        self.assertIsNone(self.tracker.observe(status))

    def test_truncated_packets(self):
        self.assertEqual(describe_status(b"\x02"), "")
        self.assertEqual(describe_status(b"\x03\x00\x00"), "")
        self.assertIsNone(self.tracker.observe(b""))
        self.tracker.observe(bytes.fromhex("02 07 80 00"))
        self.assertIn("shortened", self.tracker.observe(bytes.fromhex("02 07 80")))

    def test_status_and_little_endian_addresses(self):
        status = describe_status(bytes.fromhex("02 07 85 00 1c 00 36 00 ff"))
        self.assertIn("flags=0x07, effect=5, playing", status)
        self.assertIn("updated addresses=001c, 0036", status)
        self.assertIn("effect=5, stopped", describe_status(bytes.fromhex("02 07 05")))


if __name__ == "__main__":
    unittest.main()
