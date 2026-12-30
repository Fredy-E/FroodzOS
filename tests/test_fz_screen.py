import importlib.machinery
import importlib.util
import struct
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
loader = importlib.machinery.SourceFileLoader("fz_screen", str(OVERLAY / "usr/local/sbin/fz-screen"))
spec = importlib.util.spec_from_loader("fz_screen", loader)
S = importlib.util.module_from_spec(spec)
loader.exec_module(S)

GOOD = {"width": 2, "height": 1, "format": b"XR24", "handle": 5, "pitch": 8, "offset": 0, "modifier": 0}


class Picture(unittest.TestCase):
    def test_colours_come_out_right_in_both_byte_orders(self):
        self.assertEqual(S.to_rgb(bytes((1, 2, 3, 0, 4, 5, 6, 0)), S.RED_AT[b"XR24"]), bytes((3, 2, 1, 6, 5, 4)))
        self.assertEqual(S.to_rgb(bytes((1, 2, 3, 0, 4, 5, 6, 0)), S.RED_AT[b"XB24"]), bytes((1, 2, 3, 4, 5, 6)))

    def test_png_is_complete(self):
        data = S.png(2, 1, [bytes(range(6))])
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), (2, 1))
        size = struct.unpack(">I", data[33:37])[0]
        self.assertEqual(zlib.decompress(data[41:41 + size]), b"\0" + bytes(range(6)))

    def test_refuses_what_it_cannot_read_instead_of_saving_nonsense(self):
        self.assertEqual(S.why_not(GOOD), "")
        for change in ({"format": b"NV12"}, {"modifier": 1}, {"handle": 0}, {"width": 0}, {"pitch": 4}):
            self.assertTrue(S.why_not({**GOOD, **change}), change)

    def test_no_display_driver_gives_a_reason(self):
        self.assertEqual(S.grab(str(ROOT / "no-such-card*")), (None, "no display driver found"))


class SpeakerBusRule(unittest.TestCase):
    def test_only_on_the_laptop_and_only_that_bus(self):
        text = (OVERLAY / "etc/udev/rules.d/90-froodzos-speaker-bus.rules").read_text(encoding="ascii")
        rules = [line for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual(len(rules), 1)
        for part in ('KERNEL=="6b10000.soundwire"', 'DRIVER=="qcom-soundwire"', 'ATTR{[dmi/id]product_name}=="83N3"',
                     'ATTR{power/control}="on"'):
            self.assertIn(part, rules[0])


if __name__ == "__main__":
    unittest.main()
