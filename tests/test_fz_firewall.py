#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the FroodzOS firewall: ruleset, service wiring, fz-firewall CLI with a stub nft."""
import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "builder/public-image/rootfs-overlay"
NFT = OVL / "etc/froodzos/firewall.nft"
UNIT = OVL / "etc/systemd/system/fz-firewall.service"
SCRIPT = OVL / "usr/local/sbin/fz-firewall"
DOC = ROOT / "docs/FIREWALL.md"
LOADER = importlib.machinery.SourceFileLoader("fz_firewall", str(SCRIPT))
SPEC = importlib.util.spec_from_loader("fz_firewall", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_firewall"] = MOD
LOADER.exec_module(MOD)

ON_TABLE = """table inet froodzos {
\tchain input {
\t\ttype filter hook input priority filter; policy drop;
\t\tiifname "lo" accept
\t\tcounter packets 0 bytes 0 drop
\t}
}
"""
ACCEPT_TABLE = ON_TABLE.replace("policy drop;", "policy accept;")


class FirewallFiles(unittest.TestCase):
    def test_ruleset_replaces_only_its_own_table_and_drops_input(self):
        text = NFT.read_text(encoding="utf-8")
        self.assertIn("table inet froodzos\ndelete table inet froodzos", text)
        self.assertNotIn("flush ruleset", text)
        self.assertIn("type filter hook input priority filter; policy drop;", text)
        self.assertNotIn("hook forward", text)
        rules = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        self.assertEqual(len(re.findall(r"\bcounter\b", rules)), 1)
        self.assertRegex(rules, r"counter\s+drop")

    def test_ruleset_accepts_the_documented_traffic_only(self):
        text = NFT.read_text(encoding="utf-8")
        for fragment in (
                'iifname "lo" accept', "ct state invalid drop", "ct state established,related accept",
                "udp sport 67 udp dport 68 accept", "ip6 saddr fe80::/10 udp dport 546 accept",
                "destination-unreachable", "packet-too-big", "time-exceeded", "parameter-problem",
                "nd-router-solicit", "nd-router-advert", "nd-neighbor-solicit", "nd-neighbor-advert",
                "mld-listener-query", "mld-listener-report", "mld2-listener-report", "ip protocol igmp accept",
                "icmp type echo-request limit rate 10/second burst 20 packets accept",
                "icmpv6 type echo-request limit rate 10/second burst 20 packets accept",
                "ip daddr 224.0.0.251 udp dport 5353 accept",
                "ip6 daddr ff02::fb udp dport 5353 accept",
                'iifname "waydroid0" udp dport 53 accept',
                'iifname "waydroid0" tcp dport 53 accept',
                'iifname "waydroid0" udp dport 67 accept'):
            self.assertIn(fragment, text)
        waydroid_lines = [line for line in text.splitlines() if "waydroid0" in line]
        self.assertEqual(len(waydroid_lines), 3)
        self.assertNotIn("dport 22", text)

    def test_unit_orders_before_network_and_keeps_module_loading_possible(self):
        text = UNIT.read_text(encoding="utf-8")
        for line in ("Wants=network-pre.target", "Before=network-pre.target",
                     "Before=NetworkManager.service", "Type=oneshot", "RemainAfterExit=yes",
                     "ExecStart=/usr/local/sbin/fz-firewall reload",
                     "NoNewPrivileges=yes", "ProtectSystem=strict", "CapabilityBoundingSet=CAP_NET_ADMIN",
                     "WantedBy=multi-user.target"):
            self.assertIn(line, text)
        directives = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        self.assertIn("AF_NETLINK", directives)
        self.assertNotIn("PrivateNetwork=yes", directives)
        self.assertNotIn("ProtectKernelModules=yes", directives)
        self.assertNotIn("User=", directives)
        self.assertNotIn("ExecStart=-", directives)

    def test_script_ruleset_and_unit_have_lf_spdx_and_expected_headers(self):
        for path, header in ((SCRIPT, "#!/usr/bin/env python3"),
                             (NFT, "#!/usr/sbin/nft -f")):
            data = path.read_bytes()
            self.assertNotIn(b"\r", data)
            self.assertTrue(data.startswith(header.encode()), path)
            self.assertIn(b"SPDX-License-Identifier: GPL-2.0-or-later", data)
        unit = UNIT.read_bytes()
        self.assertNotIn(b"\r", unit)
        self.assertTrue(unit.startswith(b"# SPDX-License-Identifier: GPL-2.0-or-later\n"))
        self.assertIn("status", SCRIPT.read_text(encoding="utf-8"))
        self.assertIn("reload", SCRIPT.read_text(encoding="utf-8"))

    def test_docs_cover_blocked_working_state_optional_lines_and_laptop_gap(self):
        text = DOC.read_text(encoding="utf-8")
        self.assertIn("not yet tested on the laptop", text.lower())
        for phrase in ("fz-firewall status", "fz-firewall check", "KDE Connect", "Printing",
                       "Waydroid", "receiving files", "screen sharing"):
            self.assertIn(phrase.lower(), text.lower())
        self.assertGreaterEqual(text.count("nft insert rule inet froodzos input"), 3)

    def test_module_parse_accepts_only_input_policy_drop(self):
        self.assertTrue(MOD.CHAIN_INPUT.search(ON_TABLE))
        self.assertFalse(MOD.CHAIN_INPUT.search(ACCEPT_TABLE))
        self.assertFalse(MOD.CHAIN_INPUT.search('table inet froodzos {\n\tchain output {\n\t\tpolicy drop;\n\t}\n}'))


STUB_NFT = r'''#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_NFT_LOG"
if [ "$1" = "-f" ]; then
  printf '%s' "${FAKE_NFT_LOAD_OUT:-}"
  printf '%s' "${FAKE_NFT_LOAD_ERR:-}" >&2
  exit "${FAKE_NFT_LOAD_RC:-0}"
fi
printf '%s' "${FAKE_NFT_LIST_OUT:-}"
printf '%s' "${FAKE_NFT_LIST_ERR:-}" >&2
exit "${FAKE_NFT_LIST_RC:-0}"
'''


@unittest.skipIf(sys.platform == "win32", "stub nft on PATH needs a POSIX host")
class FirewallCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-firewall-test-")
        self.addCleanup(self.tmp.cleanup)
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        self.log = Path(self.tmp.name) / "nft.log"
        self.nft = self.bin / "nft"
        self.nft.write_bytes(STUB_NFT.encode("utf-8"))
        self.nft.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
                        FAKE_NFT_LOG=str(self.log), FZ_FIREWALL_UID="0",
                        PYTHONDONTWRITEBYTECODE="1")

    def run_cli(self, *args, **extra):
        env = dict(self.env, **extra)
        return subprocess.run([sys.executable, "-B", str(SCRIPT)] + list(args),
                              capture_output=True, text=True, env=env, timeout=20)

    def calls(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def test_check_and_status_pass_when_table_and_policy_drop_are_loaded(self):
        for command in ("check", "status"):
            result = self.run_cli(command, FAKE_NFT_LIST_OUT=ON_TABLE)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("firewall: ON", result.stdout)
            self.assertIn("policy drop", result.stdout)
        self.assertIn("list table inet froodzos", self.calls()[0])

    def test_check_fails_when_table_is_missing(self):
        result = self.run_cli("check", FAKE_NFT_LIST_RC="1",
                              FAKE_NFT_LIST_ERR="Error: Could not process rule: No such file or directory\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("firewall: OFF", result.stdout)
        self.assertIn("not loaded", result.stdout)

    def test_check_fails_when_policy_is_not_drop(self):
        result = self.run_cli("check", FAKE_NFT_LIST_OUT=ACCEPT_TABLE)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("firewall: OFF", result.stdout)
        self.assertIn("policy drop", result.stdout)

    def test_check_fails_when_nft_fails_or_is_missing(self):
        result = self.run_cli("check", FAKE_NFT_LIST_RC="1", FAKE_NFT_LIST_ERR="nft exploded\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("firewall: OFF", result.stdout)
        self.assertIn("nft list failed: nft exploded", result.stdout)
        result = self.run_cli("check", FZ_FIREWALL_NFT="/nonexistent/nft")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("firewall: OFF", result.stdout)

    def test_normal_user_is_told_root_is_required_and_nft_is_not_called(self):
        result = self.run_cli("check", FZ_FIREWALL_UID="1000", FAKE_NFT_LIST_OUT=ON_TABLE)
        self.assertEqual(result.returncode, 2)
        self.assertIn("root is required", result.stderr)
        self.assertIn("sudo fz-firewall check", result.stderr)
        self.assertNotIn("firewall: ON", result.stdout)
        self.assertEqual(self.calls(), [])

    def test_reload_loads_the_ruleset_then_verifies_it(self):
        rules = Path(self.tmp.name) / "firewall.nft"
        rules.write_text("table inet froodzos {}\n", encoding="utf-8")
        result = self.run_cli("reload", FZ_FIREWALL_RULES=str(rules), FAKE_NFT_LIST_OUT=ON_TABLE)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("firewall: ON", result.stdout)
        self.assertEqual(self.calls(), ["-f " + str(rules), "list table inet froodzos"])

    def test_reload_failure_exits_non_zero_and_reports_off(self):
        rules = Path(self.tmp.name) / "firewall.nft"
        rules.write_text("table inet froodzos {}\n", encoding="utf-8")
        result = self.run_cli("reload", FZ_FIREWALL_RULES=str(rules), FAKE_NFT_LOAD_RC="1",
                              FAKE_NFT_LOAD_ERR="Error: Could not process rule: No such file or directory\n",
                              FAKE_NFT_LIST_RC="1", FAKE_NFT_LIST_ERR="No such file or directory\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("reload failed", result.stderr)
        self.assertIn("firewall: OFF", result.stdout)

    def test_reload_without_a_ruleset_fails_without_calling_nft(self):
        result = self.run_cli("reload", FZ_FIREWALL_RULES=str(Path(self.tmp.name) / "absent.nft"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("rules file not found", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_usage_is_rejected(self):
        result = self.run_cli("bogus")
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: fz-firewall status | check | reload", result.stderr)


if __name__ == "__main__":
    unittest.main()
