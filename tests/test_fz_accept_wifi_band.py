#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the Wi-Fi band evidence fz-accept records: INFO only, bounded, and privacy-safe."""
import contextlib
import importlib.machinery
import importlib.util
import io
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin/fz-accept"
LOADER = importlib.machinery.SourceFileLoader("fz_accept_wifi_band", str(TOOL))
SPEC = importlib.util.spec_from_loader("fz_accept_wifi_band", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_accept_wifi_band"] = MOD
LOADER.exec_module(MOD)

IW_DEV = "phy#0\n\tInterface wlan0\n\t\tifindex 3\n\t\ttype managed\n"
FAKE_MAC = ":".join(["02", "1a", "2b", "3c", "4d", "5e"])
FAKE_SCAN_MAC = ":".join(["11", "22", "33", "44", "55", "66"])
FAKE_OTHER_MAC = ":".join(["de", "ad", "be", "ef", "00", "01"])


def iw_link(freq, signal="-52 dBm", tx="866.7 MBit/s"):
    return ("Connected to %s (on wlan0)\n"
            "\tSSID: SecretHomeNet\n"
            "\tfreq: %s\n"
            "\tsignal: %s\n"
            "\trx bitrate: 6.0 MBit/s\n"
            "\ttx bitrate: %s\n" % (FAKE_MAC, freq, signal, tx))


def scan_block(freq, ssid="NeighbourNet", bssid=FAKE_SCAN_MAC):
    return ("BSS %s(on wlan0)\n"
            "\tlast seen: 1234.5 ms ago\n"
            "\tSSID: %s\n"
            "\tfreq: %s\n"
            "\tsignal: -60.00 dBm\n" % (bssid, ssid, freq))


class BandRanges(unittest.TestCase):
    def test_band_edges_are_exact(self):
        for freq, band in ((2400, "2.4 GHz"), (2412, "2.4 GHz"), (2484, "2.4 GHz"), (2500, "2.4 GHz"),
                           (2399, "unknown"), (2501, "unknown"),
                           (4900, "5 GHz"), (5180, "5 GHz"), (5900, "5 GHz"),
                           (4899, "unknown"), (5901, "unknown"),
                           (5925, "6 GHz"), (6115, "6 GHz"), (7125, "6 GHz"),
                           (5924, "unknown"), (7126, "unknown")):
            self.assertEqual(MOD.frequency_band(freq), band, freq)
        self.assertEqual(MOD.frequency_band(None), "unknown")
        self.assertEqual(MOD.frequency_band("not a frequency"), "unknown")

    def test_channel_from_frequency(self):
        self.assertEqual(MOD.frequency_channel(2437), 6)   # 2.4 GHz channel 6
        self.assertEqual(MOD.frequency_channel(5180), 36)  # 5 GHz channel 36
        self.assertEqual(MOD.frequency_channel(6115), 33)  # 6 GHz channel 33
        self.assertIsNone(MOD.frequency_channel(None))


class BandChecks(unittest.TestCase):
    def setUp(self):
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        self.calls = []

    CACHED_IW = " (cached scan results from iw scan dump, no new scan started; age unknown, may be stale)"
    CACHED_NMCLI = " (cached scan results from nmcli --rescan no, no new scan started; age unknown, may be stale)"

    def run_band(self, iw_dev=(0, IW_DEV), link=(0, ""), dump=(0, ""),
                 nmcli_dev=(0, "wlan0:wifi:connected\n"), nmcli_rows=(0, ""), nmcli_freq=(0, "")):
        def fake_sh(cmd, timeout=60):
            self.calls.append((cmd, timeout))
            if cmd == "iw dev":
                return iw_dev
            if re.fullmatch(r"iw dev \S+ link", cmd):
                return link
            if re.fullmatch(r"iw dev \S+ scan dump", cmd):
                return dump
            if cmd == "nmcli -t -f DEVICE,TYPE dev":
                return nmcli_dev
            if re.fullmatch(r"nmcli -t --rescan no -f FREQ dev wifi list ifname \S+", cmd):
                return nmcli_freq
            if "dev wifi" in cmd:
                return nmcli_rows
            return 127, "not found"
        with mock.patch.object(MOD, "sh", fake_sh):
            MOD.check_wifi_band()
        return {r["id"]: r for r in MOD.RESULTS}

    def test_24_ghz_link_and_scan_dump(self):
        results = self.run_band(link=(0, iw_link(2437)),
                                dump=(0, scan_block(2437) + scan_block(2462) + scan_block(5180)))
        band = results["wifi-band"]
        self.assertEqual(band["status"], "info")
        self.assertIn("2437 MHz", band["detail"])
        self.assertIn("band 2.4 GHz", band["detail"])
        self.assertIn("channel 6", band["detail"])
        self.assertIn("-52 dBm", band["detail"])
        self.assertIn("866.7 MBit/s", band["detail"])
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertEqual(results["wifi-scan"]["detail"],
                         "2 access points on 2.4 GHz, 1 on 5 GHz, 0 on 6 GHz" + self.CACHED_IW)
        self.assertFalse([c for c in self.calls if "dev wifi" in c[0]])

    def test_scan_dump_counts_all_bands_and_ignores_other_fields(self):
        results = self.run_band(link=(0, iw_link(5180)),
                                dump=(0, scan_block(2437) + scan_block(5180) + scan_block(6115) + scan_block(900)))
        self.assertEqual(results["wifi-scan"]["detail"],
                         "1 access points on 2.4 GHz, 1 on 5 GHz, 1 on 6 GHz, 1 unknown band" + self.CACHED_IW)

    def test_cached_results_on_only_one_band_report_zeros_for_the_others(self):
        results = self.run_band(link=(0, iw_link(5240)), dump=(0, scan_block(5240)))
        detail = results["wifi-scan"]["detail"]
        self.assertEqual(detail, "0 access points on 2.4 GHz, 1 on 5 GHz, 0 on 6 GHz" + self.CACHED_IW)
        self.assertNotIn("none", detail.lower())

    def test_empty_scan_dump_falls_back_to_nmcli_no_rescan(self):
        results = self.run_band(link=(0, iw_link(2437)), dump=(0, ""),
                                nmcli_freq=(0, "2412 MHz\n2437 MHz\n5180 MHz\n6115 MHz\n"))
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertEqual(results["wifi-scan"]["detail"],
                         "2 access points on 2.4 GHz, 1 on 5 GHz, 1 on 6 GHz" + self.CACHED_NMCLI)
        self.assertTrue(any(" scan dump" in c[0] for c in self.calls))
        self.assertTrue(any("--rescan no -f FREQ" in c[0] for c in self.calls))

    def test_dump_refused_falls_back_to_nmcli(self):
        results = self.run_band(link=(0, iw_link(2437)),
                                dump=(240, "command failed: Operation not permitted (-1)"),
                                nmcli_freq=(0, "5240 MHz\n"))
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertEqual(results["wifi-scan"]["detail"],
                         "0 access points on 2.4 GHz, 1 on 5 GHz, 0 on 6 GHz" + self.CACHED_NMCLI)

    def test_both_sources_failing_is_one_short_info_line(self):
        results = self.run_band(link=(0, iw_link(2437)),
                                dump=(240, "command failed: Device or resource busy (-16)"),
                                nmcli_freq=(10, "Error: failed to list Wi-Fi networks"))
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertEqual(results["wifi-scan"]["detail"],
                         "scan results not available: iw scan dump: device busy; nmcli: exit 10")

    def test_both_sources_empty_is_info_unavailable(self):
        results = self.run_band(link=(0, iw_link(2437)), dump=(0, ""), nmcli_freq=(0, ""))
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertEqual(results["wifi-scan"]["detail"],
                         "scan results not available: iw scan dump: no cached results; nmcli: no cached results")

    def test_5_ghz_link(self):
        results = self.run_band(link=(0, iw_link(5180, "-45 dBm", "1201.0 MBit/s")), dump=(0, scan_block(5180)))
        detail = results["wifi-band"]["detail"]
        self.assertIn("5180 MHz", detail)
        self.assertIn("band 5 GHz", detail)
        self.assertIn("channel 36", detail)
        self.assertIn("-45 dBm", detail)
        self.assertIn("1201.0 MBit/s", detail)

    def test_6_ghz_link(self):
        results = self.run_band(link=(0, iw_link(6115, "-50 dBm", "1441.2 MBit/s")), dump=(0, scan_block(6115)))
        detail = results["wifi-band"]["detail"]
        self.assertIn("6115 MHz", detail)
        self.assertIn("band 6 GHz", detail)
        self.assertIn("channel 33", detail)

    def test_not_connected_is_information(self):
        results = self.run_band(link=(0, "Not connected.\n"), dump=(0, scan_block(2437)))
        self.assertEqual(results["wifi-band"]["status"], "info")
        self.assertEqual(results["wifi-band"]["detail"], "not connected")
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertFalse([c for c in self.calls if "dev wifi" in c[0]])

    def test_timeout_is_bounded_per_command_and_both_timeouts_are_info(self):
        results = self.run_band(link=(0, iw_link(2437)),
                                dump=(124, "timed out after 20 s"),
                                nmcli_freq=(124, "timed out after 20 s"))
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertEqual(results["wifi-scan"]["detail"],
                         "scan results not available: iw scan dump: timed out after 20 s; "
                         "nmcli: timed out after 20 s")
        bounded = [c for c in self.calls if " scan dump" in c[0] or "--rescan no -f FREQ" in c[0]]
        self.assertEqual(len(bounded), 2)
        for _cmd, timeout in bounded:
            self.assertEqual(timeout, MOD.WIFI_SCAN_TIMEOUT)

    def test_dump_timeout_falls_back_to_nmcli(self):
        results = self.run_band(link=(0, iw_link(2437)),
                                dump=(124, "timed out after 20 s"),
                                nmcli_freq=(0, "2437 MHz\n"))
        self.assertEqual(results["wifi-scan"]["detail"],
                         "1 access points on 2.4 GHz, 0 on 5 GHz, 0 on 6 GHz" + self.CACHED_NMCLI)

    def test_malformed_output_never_raises(self):
        results = self.run_band(iw_dev=(0, "phy#0\n"), link=(0, "not an iw link\n"),
                                dump=(0, "not a BSS block\n"),
                                nmcli_rows=(0, "also not a row\n"),
                                nmcli_freq=(0, "garbage line\n"))
        self.assertEqual(results["wifi-band"]["status"], "info")
        self.assertTrue(results["wifi-band"]["detail"].startswith("unknown"))
        self.assertEqual(results["wifi-scan"]["status"], "info")
        self.assertIn("0 access points on 2.4 GHz", results["wifi-scan"]["detail"])

    def test_unusable_iw_link_falls_back_to_the_active_nmcli_row(self):
        results = self.run_band(iw_dev=(1, "iw: command not found"), link=(1, "iw: command not found"),
                                nmcli_rows=(0, "*:5745 MHz:71:866 Mbit/s\n:2412 MHz:40:130 Mbit/s\n"))
        detail = results["wifi-band"]["detail"]
        self.assertIn("5745 MHz", detail)
        self.assertIn("band 5 GHz", detail)
        self.assertIn("channel 149", detail)
        self.assertIn("signal 71/100", detail)
        self.assertIn("bitrate 866 Mbit/s", detail)

    def test_no_command_line_triggers_a_new_scan(self):
        scenarios = (
            {"link": (0, iw_link(2437)), "dump": (0, scan_block(2437))},
            {"link": (0, iw_link(2437)), "dump": (0, ""), "nmcli_freq": (0, "5180 MHz\n")},
            {"link": (0, iw_link(2437)), "dump": (240, "Operation not permitted"),
             "nmcli_freq": (10, "Error")},
        )
        for kwargs in scenarios:
            self.run_band(**kwargs)
        self.assertTrue(self.calls)
        self.assertTrue(any(" scan dump" in cmd for cmd, _ in self.calls))
        for cmd, _timeout in self.calls:
            self.assertEqual(cmd.count(" scan"), cmd.count(" scan dump"), cmd)
            self.assertNotIn("--rescan yes", cmd)
            self.assertNotIn("--rescan auto", cmd)

    def test_privacy_ssid_and_mac_never_reach_the_report_or_the_console(self):
        sample_link = iw_link(5180)
        sample_scan = scan_block(2437, "FroodzSecretNet", FAKE_OTHER_MAC)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            results = self.run_band(link=(0, sample_link), dump=(0, sample_scan))
        text = "\n".join("[%s] %s: %s" % (r["status"].upper(), r["title"], r["detail"])
                         for r in MOD.RESULTS)
        for leak in ("SecretHomeNet", FAKE_MAC, "FroodzSecretNet", FAKE_OTHER_MAC,
                     "SSID", "BSSID", FAKE_SCAN_MAC):
            self.assertNotIn(leak, text)
            self.assertNotIn(leak, out.getvalue())
        self.assertEqual({r["status"] for r in results.values()}, {"info"})
        self.assertEqual(MOD.verdict(MOD.RESULTS)[0], "PASS")

    def test_privacy_nmcli_freq_output_leaks_no_ssid_or_mac(self):
        freq_text = "2437 MHz\nFroodzSecretNet %s\n" % FAKE_OTHER_MAC
        results = self.run_band(link=(0, iw_link(2437)), dump=(0, ""), nmcli_freq=(0, freq_text))
        self.assertNotIn("FroodzSecretNet", results["wifi-scan"]["detail"])
        self.assertNotIn(FAKE_OTHER_MAC, results["wifi-scan"]["detail"])
        self.assertIn("1 access points on 2.4 GHz", results["wifi-scan"]["detail"])


if __name__ == "__main__":
    unittest.main()
