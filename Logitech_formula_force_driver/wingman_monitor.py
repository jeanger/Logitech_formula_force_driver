"""Read-only raw USB monitor for the WingMan Formula Force.

Close either driver before running. By default only changed packets are
printed, including changes in every status byte. --all also prints duplicates.
The status interpretation comes from Linux iforce-packets.c; it is not yet
independently verified for every firmware revision of this wheel.
"""
import argparse
import time

VID, PID = 0x046D, 0xC291


def describe_status(packet):
    """Interpret a raw USB status packet (ID byte included), without guessing."""
    if len(packet) < 3 or packet[0] != 0x02:
        return ""
    flags, effect = packet[1:3]
    state = "playing" if effect & 0x80 else "stopped"
    # Linux iforce receives the payload without ID; its address list starts
    # at payload index 3, i.e. USB packet index 4. Ignore any incomplete word.
    addresses = [
        int.from_bytes(packet[i:i + 2], "little")
        for i in range(4, len(packet) - 1, 2)
    ]
    suffix = " updated addresses=" + ", ".join(f"{a:04x}" for a in addresses) if addresses else ""
    return f"Linux interpretation: flags=0x{flags:02x}, effect={effect & 0x7f}, {state}{suffix}"


class PacketTracker:
    """Track complete packets per ID; do not mask potential status information."""
    def __init__(self):
        self.last = {}

    def observe(self, packet, show_all=False):
        if not packet:
            return None
        packet = bytes(packet)
        previous = self.last.get(packet[0])
        if previous == packet and not show_all:
            return None
        self.last[packet[0]] = packet
        marks = ""
        if previous is not None:
            marks = " ".join(
                "^^" if i >= len(previous) or b != previous[i] else "  "
                for i, b in enumerate(packet)
            )
            if len(packet) < len(previous):
                marks += " (packet shortened)"
        return marks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="print identical packets too")
    args = parser.parse_args()

    import usb.core
    import usb.util
    import libusb_package

    dev = libusb_package.find(idVendor=VID, idProduct=PID)
    if dev is None:
        parser.exit(1, "Wheel not found. Is it plugged in, set to WinUSB, and the driver closed?\n")
    dev.set_configuration()
    intf = dev.get_active_configuration()[(0, 0)]
    ep = usb.util.find_descriptor(
        intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_IN)

    print("Watching raw USB packets. Ctrl+C to stop.\n")
    tracker = PacketTracker()
    start = time.monotonic()
    try:
        while True:
            try:
                packet = bytes(dev.read(ep.bEndpointAddress, ep.wMaxPacketSize, timeout=500))
            except usb.core.USBTimeoutError:
                continue
            marks = tracker.observe(packet, args.all)
            if marks is None:
                continue
            print(f"{time.monotonic() - start:7.2f}s  {packet.hex(' ')}")
            if marks.strip():
                print(f"{'':9}{marks}")
            status = describe_status(packet)
            if status:
                print(f"{'':9}{status}")
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        usb.util.dispose_resources(dev)


if __name__ == "__main__":
    main()
