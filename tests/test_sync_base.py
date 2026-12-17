"""Run the userspace importer against two branches of a local Git fixture."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sync-base.py"
spec = importlib.util.spec_from_file_location("sync_base", SCRIPT)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


def write(name, text):
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class BaseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(contextlib.chdir(directory))

    def test_import_and_verify(self):
        git = base.git
        git("init", "-q", "-b", "ponwrt")
        git("config", "user.name", "test")
        git("config", "user.email", "test@example.org")
        git("config", "core.autocrlf", "false")
        git("config", "commit.gpgsign", "false")
        for path in base.CHECKS:
            write(f"package/{path}/Makefile", "PKG_VERSION:=1.0\nPKG_RELEASE:=1\n")
        write("package/libs/libffi/Makefile", "unchanged\n")
        write("package/base-files/Makefile", "unchanged\n")
        retired = Path("package/utils/retired/Makefile")
        write(retired, "retired\n")
        write(base.FUNCTIONS, "# old\n")
        write("package/system/procd/files/procd.sh", "# old\n")
        write("package/base-files/files/etc/profile", "/etc/profile.d/*.sh\n")
        obsolete = Path("package/utils/busybox/patches/old.patch")
        write(obsolete, "obsolete\n")
        protected = [
            "target/linux/airoha/Makefile", "package/kernel/linux/Makefile",
            "package/firmware/linux-firmware/Makefile", "package/boot/uboot-tools/Makefile",
            "package/base-files/files/sbin/sysupgrade", "feeds.conf.default",
            "package/network/config/netifd/Makefile", "package/network/config/firewall4/Makefile",
            "package/network/utils/pon-monitor/Makefile", "package/system/mtd/Makefile",
            "package/network/services/hostapd/Makefile", "package/Makefile",
            "package/network/utils/example-module/Makefile",
        ]
        for path in protected:
            write(path, "original\n")
        git("add", ".")
        git("commit", "-qm", "base")
        git("checkout", "-qb", "immortal")
        for path in protected:
            write(path, "upstream\n")
        write("package/network/utils/example-module/kernel.mk", "define KernelPackage/example\n")
        write("package/utils/unknown-driver/Makefile", "$(KERNEL_MAKE) modules\n")
        write("package/new-category/new-lib/Makefile", "new dependency\n")
        write("package/new-category/new-lib/src/Makefile", "nested\n")
        write("package/utils/kernelinfo/Makefile", "ordinary tool\n")
        retired.unlink()
        obsolete.unlink()
        write("package/utils/busybox/Makefile",
              "PKG_VERSION:=1.0\nPKG_RELEASE:=7\n"
              "\t$(INSTALL_DIR) $(1)/usr/lib/profile.d\n"
              "\t$(INSTALL_BIN) ./files/busybox-history-file.sh $(1)/usr/lib/profile.d\n"
              "\t$(INSTALL_DATA) ./files/busybox.defaults $(1)/etc/uci-defaults/50-busybox\n")
        write("package/libs/libubox/Makefile",
              "PKG_SOURCE_DATE:=2026-11-27\nPKG_SOURCE_VERSION:=184418767364\nPKG_RELEASE=1\n")
        write("package/libs/libffi/patches/new.patch", "new\n")
        write(base.FUNCTIONS, "path_normalize() { :; }\n")
        write("package/system/procd/files/procd.sh", "path_normalize /test\n")
        git("add", ".")
        git("commit", "-qm", "update")
        revision = git("rev-parse", "HEAD")
        git("checkout", "-q", "ponwrt")
        write("package/network/config/netifd/patches/local.patch", "PonWrt\n")
        git("add", ".")
        git("commit", "-qm", "local bridge patch")
        head = git("rev-parse", "HEAD")
        with contextlib.redirect_stdout(io.StringIO()):
            base.sync(revision)
        self.assertEqual(head, git("rev-parse", "HEAD"))
        for path in protected:
            self.assertEqual(Path(path).read_text(), "original\n")
        self.assertFalse(Path("package/network/utils/example-module/kernel.mk").exists())
        self.assertFalse(Path("package/utils/unknown-driver/Makefile").exists())
        self.assertFalse(retired.exists())
        self.assertEqual(Path("package/new-category/new-lib/src/Makefile").read_text(), "nested\n")
        self.assertEqual(Path("package/utils/kernelinfo/Makefile").read_text(), "ordinary tool\n")
        self.assertFalse(obsolete.exists())
        self.assertTrue(Path("package/libs/libffi/patches/new.patch").is_file())
        self.assertIn("path_normalize()", Path(base.FUNCTIONS).read_text())
        busybox = Path("package/utils/busybox/Makefile").read_text()
        self.assertIn("$(1)/etc/profile.d", busybox)
        self.assertNotIn("busybox.defaults", busybox)
        report = json.loads(base.REPORT.read_text())
        self.assertEqual(report["removed"], ["package/utils/retired"])
        self.assertIn("package/network/utils/example-module", report["protected"])
        self.assertIn("package/new-category/new-lib", report["updated"])
        self.assertNotIn("package/new-category/new-lib/src", report["updated"])
        self.assertEqual(report["expected"]["busybox"], "1.0-r7")
        self.assertEqual(report["expected"]["libubox"], "2026.11.27~18441876-r1")
        with self.assertRaisesRegex(ValueError, "clean PonWrt"):
            base.sync(revision)

    def test_custom_library_conflict_stops_sync(self):
        key = "package/libs/libubox"
        with self.assertRaisesRegex(ValueError, "divergent"):
            base.plan({key: "old"}, {key: "local"}, {key: "remote"})
        self.assertEqual(base.plan({key: "old"}, {key: "local"}, {key: "old"}), ([], []))
        with self.assertRaisesRegex(ValueError, "divergent"):
            base.plan({key: "old"}, {key: "local"}, {})

    def test_protected_recipe_cannot_be_absorbed_by_a_new_parent(self):
        original = {"package/libs/toolchain": "old"}
        with self.assertRaisesRegex(ValueError, "overlapping"):
            base.plan(original, original, {"package/libs": "new"})

    def test_unchanged_bridge_pair_can_follow_upstream(self):
        original = dict.fromkeys(base.BRIDGE, "old")
        changed = dict.fromkeys(base.BRIDGE, "new")
        self.assertEqual(base.plan(original, original, changed), (sorted(base.BRIDGE), []))

    def test_missing_helper_is_fatal(self):
        write(base.FUNCTIONS, "# missing\n")
        write("package/system/procd/files/procd.sh", "path_normalize /test\n")
        with self.assertRaisesRegex(ValueError, "path_normalize"):
            base.check_shell_compatibility()

    def test_stale_or_incomplete_image_is_rejected(self):
        ubus = "2026.11.23~faa929a7-r1"
        write(base.REPORT, json.dumps({"expected": {"libopenssl": "3.5.10-r1", "ubus": ubus}}))
        output = Path("out")
        manifest = output / "image.manifest"
        packages = ("kernel", "airoha-pond", "airoha-ponctl", "firewall4", "netifd")
        lines = "".join(f"{name} - 1\n" for name in packages)
        write(manifest, lines)
        with self.assertRaisesRegex(ValueError, "kmod-airoha-xpon"):
            base.verify(output)
        lines += "kmod-airoha-xpon - 1\n"
        write(manifest, lines + "libopenssl3 - 3.5.9-r2\n")
        with self.assertRaisesRegex(ValueError, "libopenssl"):
            base.verify(output)
        self.assertFalse((output / base.REPORT).exists())
        lines += f"libopenssl3 - 3.5.10-r1\nubus - {ubus}\n"
        write(manifest, lines + f"libubus20261028 - {ubus}\n")
        with self.assertRaisesRegex(ValueError, "ABI"):
            base.verify(output)
        write(manifest, lines + f"libubus20261123 - {ubus}\n")
        with contextlib.redirect_stdout(io.StringIO()):
            base.verify(output)
        self.assertEqual((output / base.REPORT).read_bytes(), base.REPORT.read_bytes())
