#!/usr/bin/env python3
"""Static and structural unit tests for files/ overlay templates and scripts."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class OverlayFilesTests(unittest.TestCase):
    def test_honk_config_template_format_and_hygiene(self) -> None:
        path = REPO_ROOT / "files" / "etc" / "honk" / "config.dae"
        raw = path.read_bytes()
        self.assertNotIn(b"\r", raw, "config.dae must use LF line endings")
        self.assertTrue(raw.endswith(b"\n"), "config.dae must end with a trailing newline")

        text = raw.decode("utf-8")

        # Verify 4-space indentation consistency (no 2-space indented lines).
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            lead = len(line) - len(line.lstrip(" "))
            self.assertEqual(
                lead % 4,
                0,
                f"Line {lineno} has non-4-space indentation ({lead} spaces): {line!r}",
            )

        # Public repo template must not leak private LAN IPs, subscriptions, or proxy node URLs.
        self.assertNotRegex(text, r"\b192\.168\.\d+\.\d+\b")
        self.assertNotRegex(text, r"(?:vless|vmess|trojan|ss|hysteria2?)://")
        self.assertNotRegex(text, r"(?m)^subscription\s*\{")
        self.assertRegex(text, r"(?ms)^node \{\n\}$")

        # Verify DNS upstream declarations cover every upstream referenced in routing.
        upstream_block = re.search(r"(?ms)^    upstream \{(.*?)^    \}", text)
        self.assertIsNotNone(upstream_block)
        declared = set(
            re.findall(r"^\s+([A-Za-z0-9_]+):", upstream_block.group(1), re.MULTILINE)
        )
        self.assertTrue({"ali_dns", "google_dns", "cf_dns", "router_dns"}.issubset(declared))

        req_block = re.search(r"(?ms)^        request \{(.*?)^        \}", text)
        self.assertIsNotNone(req_block)
        for target in re.findall(r"->\s*([A-Za-z0-9_]+)", req_block.group(1)):
            if target != "reject":
                self.assertIn(target, declared)
        fb = re.search(r"^\s+fallback:\s*([A-Za-z0-9_]+)", req_block.group(1), re.MULTILINE)
        self.assertIsNotNone(fb)
        self.assertIn(fb.group(1), declared)

    def test_airoha_irq_affinity_dynamic_and_upstream_safe(self) -> None:
        path = REPO_ROOT / "files" / "etc" / "init.d" / "airoha-irq-affinity"
        raw = path.read_bytes()
        self.assertNotIn(b"\r", raw, "airoha-irq-affinity must use LF line endings")
        text = raw.decode("utf-8")

        self.assertTrue(text.startswith("#!/bin/sh /etc/rc.common\n"))
        self.assertIn("START=24\n", text)
        self.assertIn("/proc/interrupts", text)
        self.assertIn("airoha_eth", text)
        self.assertIn("distinct_cpus", text)
        # Never hardcode specific IRQ numbers like /proc/irq/17 or /proc/irq/21.
        self.assertNotRegex(text, r"/proc/irq/\d+/")

    def test_network_defaults_script_contents(self) -> None:
        path = REPO_ROOT / "files" / "etc" / "uci-defaults" / "99-network-defaults"
        raw = path.read_bytes()
        self.assertNotIn(b"\r", raw, "99-network-defaults must use LF line endings")
        text = raw.decode("utf-8")

        self.assertIn("firewall.@defaults[0].flow_offloading='0'", text)
        self.assertIn("firewall.@defaults[0].fullcone='0'", text)
        self.assertIn("min_cache_ttl=60", text)
        self.assertIn("/etc/init.d/airoha-irq-affinity enable", text)
        self.assertIn("/etc/init.d/airoha-irq-affinity start", text)
        self.assertIn("/etc/init.d/ponwrt-net-tune enable", text)
        self.assertIn("/etc/init.d/ponwrt-net-tune start", text)

    def test_sysctl_perf_conf_syntax_and_keys(self) -> None:
        path = REPO_ROOT / "files" / "etc" / "sysctl.d" / "99-ponwrt-perf.conf"
        raw = path.read_bytes()
        self.assertNotIn(b"\r", raw, "99-ponwrt-perf.conf must use LF line endings")
        text = raw.decode("utf-8")

        kv: dict[str, str] = {}
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            self.assertIn("=", stripped, f"Invalid sysctl line {lineno}: {line!r}")
            k, v = stripped.split("=", 1)
            kv[k.strip()] = v.strip()

        self.assertEqual(kv.get("net.ipv4.tcp_slow_start_after_idle"), "0")
        self.assertEqual(kv.get("net.core.netdev_budget"), "600")
        self.assertEqual(kv.get("net.ipv4.tcp_fastopen"), "3")
        self.assertEqual(kv.get("net.ipv4.tcp_mtu_probing"), "1")
        # RAM-dependent ceilings belong in ponwrt-net-tune, not hardcoded here.
        self.assertNotIn("net.ipv4.tcp_rmem", kv)
        self.assertNotIn("net.ipv4.tcp_wmem", kv)
        self.assertNotIn("net.core.rmem_max", kv)
        self.assertNotIn("net.core.wmem_max", kv)
        self.assertNotIn("net.core.netdev_max_backlog", kv)

    def test_ram_tiered_net_tune_script(self) -> None:
        path = REPO_ROOT / "files" / "etc" / "init.d" / "ponwrt-net-tune"
        raw = path.read_bytes()
        self.assertNotIn(b"\r", raw, "ponwrt-net-tune must use LF line endings")
        text = raw.decode("utf-8")

        self.assertTrue(text.startswith("#!/bin/sh /etc/rc.common\n"))
        self.assertIn("START=12\n", text)
        self.assertIn("/proc/meminfo", text)
        self.assertIn("4194304", text)
        self.assertIn("8388608", text)
        self.assertIn("12582912", text)
        self.assertIn("1048576", text)
        self.assertIn("2097152", text)
        self.assertIn("net.core.rmem_max=$sock_max", text)
        self.assertIn("net.core.wmem_max=$sock_max", text)
        self.assertNotIn("scaling_governor", text)


if __name__ == "__main__":
    unittest.main()
