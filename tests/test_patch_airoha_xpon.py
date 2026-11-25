#!/usr/bin/env python3
"""Unit tests for scripts/patch-airoha-xpon.py and scripts/patch-luci-upnp.py."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


patch_xpon = _load_module("patch_airoha_xpon", "scripts/patch-airoha-xpon.py")
patch_upnp = _load_module("patch_luci_upnp", "scripts/patch-luci-upnp.py")


UPSTREAM_REGS_H = """\
/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _AIROHA_XPON_REGS_H_
#define _AIROHA_XPON_REGS_H_

#include <linux/bits.h>

#define AIROHA_XGPON_DBG_BWM_CHK_CTRL   0x0804
#define AIROHA_XGPON_DBG_BWM_CHK_STS    0x0808

#define AIROHA_XGPON_BWM_OTHER_TCONT_IN_BURST       BIT(13)
#define AIROHA_XGPON_BWM_O2349_NO_PLOAMU_GRANT      BIT(14)
#define AIROHA_XGPON_BWM_O2349_NO_PLOAMU_ONLY_GRANT BIT(15)
#define AIROHA_XGPON_BWM_O49_NO_DEFAULT_TCONT_GRANT BIT(16)
#define AIROHA_XGPON_BWM_O2349_CONTINUOUS_GRANT     BIT(17)

/*
 * Bits 3 and 4 select hardware generation and verification of OMCI MIC.
 */
#define AIROHA_XGPON_DBG_HW_US_OMCI_MIC  BIT(3)

#endif
"""

UPSTREAM_XGPON_C = """\
// SPDX-License-Identifier: GPL-2.0-only

#include <airoha-pon-frontend.h>
#include <linux/bitfield.h>
#include <linux/delay.h>
#include <linux/iopoll.h>
#include <linux/workqueue.h>

#include "airoha-xpon-private.h"
#include "airoha-xpon-omci.h"
#include "airoha-xpon-xgpon.h"

static void airoha_xpon_xgpon_release_mac_interfaces(struct airoha_xpon *xpon)
{
\tairoha_xgpon_update_bits(xpon, AIROHA_XGPON_MBI_MPI_STOP,
\t                         AIROHA_XGPON_MBI_MPI_STOP_MASK, 0);
}

static int airoha_xpon_xgpon_start_control(struct airoha_xpon *xpon)
{
\tif (READ_ONCE(xpon->stopping))
\t\treturn -ESHUTDOWN;

\t/* Release MAC reset after XGTC synchronization, before O2_3. */
\tairoha_xgpon_write(xpon, AIROHA_XGPON_INT_ENABLE, 0);
\tairoha_xgpon_update_bits(xpon, AIROHA_XGPON_SW_RST,
\t                         AIROHA_XGPON_MAC_RESET_RELEASED,
\t                         AIROHA_XGPON_MAC_RESET_RELEASED);
\tairoha_xpon_xgpon_counters_start(xpon);
\tairoha_xpon_xgpon_release_mac_interfaces(xpon);
\tairoha_xgpon_write(xpon, AIROHA_XGPON_US_PROF_VLD, 0);
\tairoha_xgpon_update_bits(xpon, AIROHA_XGPON_RSP_TIME,
\t                         AIROHA_XGPON_RESPONSE_TIME_MASK, 0x551);
\tairoha_xgpon_update_bits(xpon, AIROHA_XGPON_O23_O4_PLOAMU_CTRL,
\t                         AIROHA_XGPON_O23_O4_SOFTWARE_REPLY, 0);
\treturn 0;
}
"""

PR14_XGPON_C = UPSTREAM_XGPON_C.replace(
    "\tairoha_xgpon_update_bits(xpon, AIROHA_XGPON_RSP_TIME,\n"
    "\t                         AIROHA_XGPON_RESPONSE_TIME_MASK, 0x551);",
    "\t/* Match the AN7581 vendor response time for the selected upstream rate. */\n"
    "\tairoha_xgpon_update_bits(\n"
    "\t\txpon, AIROHA_XGPON_RSP_TIME, AIROHA_XGPON_RESPONSE_TIME_MASK,\n"
    "\t\txpon->active_mode == AIROHA_XPON_MODE_XGSPON ?\n"
    "\t\t\tAIROHA_XGPON_RESPONSE_TIME_XGSPON :\n"
    "\t\t\tAIROHA_XGPON_RESPONSE_TIME_XGPON);",
)

UPSTREAM_UNCONDITIONAL_FIX_XGPON_C = UPSTREAM_XGPON_C.replace(
    "\tairoha_xgpon_write(xpon, AIROHA_XGPON_US_PROF_VLD, 0);",
    "\tairoha_xgpon_write(xpon, AIROHA_XGPON_US_PROF_VLD, 0);\n"
    "\tairoha_xgpon_write(xpon, AIROHA_XGPON_DBG_BWM_CHK_CTRL, 0x00820000);",
)

UPSTREAM_PARAM_FIX_XGPON_C = """\
// SPDX-License-Identifier: GPL-2.0-only

#include <airoha-pon-frontend.h>
#include <linux/module.h>
#include <linux/workqueue.h>

#include "airoha-xpon-xgpon.h"

static bool xgpon_stock_bwmap;
module_param(xgpon_stock_bwmap, bool, 0400);

static int airoha_xpon_xgpon_start_control(struct airoha_xpon *xpon)
{
\tairoha_xgpon_write(xpon, AIROHA_XGPON_US_PROF_VLD, 0);
\tif (xgpon_stock_bwmap)
\t\tairoha_xgpon_write(xpon, AIROHA_XGPON_DBG_BWM_CHK_CTRL,
\t\t                   AIROHA_XGPON_BWM_CHK_CTRL_STOCK);
\treturn 0;
}
"""

UPSTREAM_DIAGNOSTICS_C = """\
// SPDX-License-Identifier: GPL-2.0-only

static int pon_mac_debug_show(struct seq_file *m, void *unused)
{
\tstruct airoha_xpon *xpon = m->private;
\tbool available, epon;

\tmutex_lock(&xpon->state_lock);
\tavailable = xpon->active_mode_valid && xpon->mac_initialized;
\tseq_printf(m, "available: %d\\n", available);
\tif (!available)
\t\tgoto out;
\tepon = airoha_xpon_mode_is_epon(xpon->active_mode);
\tif (epon) {
\t\tairoha_xpon_epon_debug_mac(xpon, m);
\t} else {
\t\tseq_printf(m,
\t\t           "interrupt_status: 0x%08x\\n"
\t\t           "interrupt_enable: 0x%08x\\n"
\t\t           "fifo_error: 0x%08x\\n"
\t\t           "tx_error: 0x%08x\\n"
\t\t           "rx_error: 0x%08x\\n"
\t\t           "mbi_mpi_stop: 0x%08x\\n",
\t\t           airoha_xgpon_read(xpon, AIROHA_XGPON_INT_STATUS),
\t\t           airoha_xgpon_read(xpon, AIROHA_XGPON_INT_ENABLE),
\t\t           airoha_xgpon_read(xpon, AIROHA_XGPON_FIFO_ERR_STS),
\t\t           airoha_xgpon_read(xpon, AIROHA_XGPON_TX_ERR_STS),
\t\t           airoha_xgpon_read(xpon, AIROHA_XGPON_RX_ERR_STS),
\t\t           airoha_xgpon_read(xpon, AIROHA_XGPON_MBI_MPI_STOP));
\t}
out:
\tmutex_unlock(&xpon->state_lock);
\treturn 0;
}
"""

UPSTREAM_MAKEFILE = """\
# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/kernel.mk

PKG_NAME:=airoha-xpon
PKG_RELEASE:=70
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define KernelPackage/airoha-xpon
  SUBMENU:=Network Devices
  TITLE:=Airoha AN7581/AN7583 xPON MAC support
  DEPENDS:=@(TARGET_airoha_an7581||TARGET_airoha_an7583) +kmod-airoha-pon-frontend
  FILES:=$(PKG_BUILD_DIR)/airoha-xpon.ko
  AUTOLOAD:=$(call AutoProbe,airoha-xpon)
  KCONFIG:=
endef

define Build/Compile
\t$(KERNEL_MAKE) M="$(PKG_BUILD_DIR)" modules
endef

$(eval $(call KernelPackage,airoha-xpon))
"""

UPSTREAM_LUCI_UPNP = """\
\t\t\tif (nft) {
\t\t\t\tfor (let line = nft.read('line'), num = 1; length(line); line = nft.read('line')) {
\t\t\t\t\tlet m = match(line, /^\\t\\tiif ".+" @nh,72,8 (0x6|0x11) th dport ([0-9]+) dnat ip to ([0-9.]+):([0-9]+)/);
\t\t\t\t}
\t\t\t}
"""


def _write_pkg_tree(
    root: Path,
    *,
    regs_h: str = UPSTREAM_REGS_H,
    xgpon_c: str = UPSTREAM_XGPON_C,
    diagnostics_c: str = UPSTREAM_DIAGNOSTICS_C,
    makefile: str = UPSTREAM_MAKEFILE,
) -> Path:
    src = root / "src"
    src.mkdir(parents=True, exist_ok=True)
    (src / "airoha-xpon-regs.h").write_text(regs_h, encoding="utf-8", newline="\n")
    (src / "airoha-xpon-xgpon.c").write_text(xgpon_c, encoding="utf-8", newline="\n")
    (src / "airoha-xpon-diagnostics.c").write_text(
        diagnostics_c, encoding="utf-8", newline="\n"
    )
    (root / "Makefile").write_text(makefile, encoding="utf-8", newline="\n")
    return root


def _run_main(mod, argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = mod.main(argv)
    return rc, out.getvalue(), err.getvalue()


class PatchAirohaXponTests(unittest.TestCase):
    def test_current_upstream_patch_and_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(Path(tmp))

            rc, out, err = _run_main(patch_xpon, [str(pkg)])
            self.assertEqual(rc, 0, err)
            self.assertEqual(err, "")
            self.assertIn("patched", out)

            regs = (pkg / "src" / "airoha-xpon-regs.h").read_text(encoding="utf-8")
            xgpon = (pkg / "src" / "airoha-xpon-xgpon.c").read_text(encoding="utf-8")
            diag = (pkg / "src" / "airoha-xpon-diagnostics.c").read_text(
                encoding="utf-8"
            )
            mk = (pkg / "Makefile").read_text(encoding="utf-8")

            self.assertIn("#define AIROHA_XGPON_BWM_CHK_CTRL_STOCK 0x00820000", regs)
            self.assertIn("#include <linux/module.h>", xgpon)
            self.assertIn("module_param(xgpon_stock_bwmap, bool, 0444);", xgpon)
            self.assertIn(
                "\tairoha_xgpon_write(xpon, AIROHA_XGPON_US_PROF_VLD, 0);\n"
                "\tif (xgpon_stock_bwmap)\n"
                "\t\tairoha_xgpon_write(xpon, AIROHA_XGPON_DBG_BWM_CHK_CTRL,\n"
                "\t\t                   AIROHA_XGPON_BWM_CHK_CTRL_STOCK);",
                xgpon,
            )
            self.assertIn('"bwmap_check_control: 0x%08x\\n"', diag)
            self.assertIn('"bwmap_check_status: 0x%08x\\n"', diag)
            self.assertIn("airoha_xgpon_read(xpon, AIROHA_XGPON_DBG_BWM_CHK_CTRL),", diag)
            self.assertIn("airoha_xgpon_read(xpon, AIROHA_XGPON_DBG_BWM_CHK_STS),", diag)
            self.assertIn(
                "  MODPARAMS:=$(if $(CONFIG_TARGET_airoha_an7583),xgpon_stock_bwmap=1)",
                mk,
            )
            # Ensure LF-only line endings and hard tab preserved in Makefile recipe.
            for raw_path in (
                pkg / "src" / "airoha-xpon-regs.h",
                pkg / "src" / "airoha-xpon-xgpon.c",
                pkg / "src" / "airoha-xpon-diagnostics.c",
                pkg / "Makefile",
            ):
                self.assertNotIn(b"\r\n", raw_path.read_bytes())
            self.assertIn("\t$(KERNEL_MAKE)", mk)

            snapshot = {
                p.relative_to(pkg): p.read_bytes()
                for p in pkg.rglob("*")
                if p.is_file()
            }

            # Running a second time must be a byte-identical no-op.
            rc2, out2, err2 = _run_main(patch_xpon, [str(pkg)])
            self.assertEqual(rc2, 0, err2)
            self.assertEqual(err2, "")
            self.assertNotIn("patched", out2)
            snapshot2 = {
                p.relative_to(pkg): p.read_bytes()
                for p in pkg.rglob("*")
                if p.is_file()
            }
            self.assertEqual(snapshot, snapshot2)

    def test_simulated_upstream_pr14_rsp_time_change(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(Path(tmp), xgpon_c=PR14_XGPON_C)

            rc, _, err = _run_main(patch_xpon, [str(pkg)])
            self.assertEqual(rc, 0, err)

            xgpon = (pkg / "src" / "airoha-xpon-xgpon.c").read_text(encoding="utf-8")
            self.assertIn("AIROHA_XGPON_RESPONSE_TIME_XGSPON", xgpon)
            self.assertIn("AIROHA_XGPON_BWM_CHK_CTRL_STOCK", xgpon)
            self.assertIn("module_param(xgpon_stock_bwmap, bool, 0444);", xgpon)

    def test_upstream_unconditional_fix_skips_xgpon_and_skips_modparams(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(
                Path(tmp), xgpon_c=UPSTREAM_UNCONDITIONAL_FIX_XGPON_C
            )

            rc, out, err = _run_main(patch_xpon, [str(pkg)])
            self.assertEqual(rc, 0, err)
            self.assertIn("refusing to add MODPARAMS", out)

            xgpon = (pkg / "src" / "airoha-xpon-xgpon.c").read_text(encoding="utf-8")
            regs = (pkg / "src" / "airoha-xpon-regs.h").read_text(encoding="utf-8")
            mk = (pkg / "Makefile").read_text(encoding="utf-8")
            diag = (pkg / "src" / "airoha-xpon-diagnostics.c").read_text(
                encoding="utf-8"
            )

            self.assertEqual(xgpon, UPSTREAM_UNCONDITIONAL_FIX_XGPON_C)
            self.assertEqual(regs, UPSTREAM_REGS_H)
            self.assertNotIn("xgpon_stock_bwmap", xgpon)
            self.assertNotIn("MODPARAMS", mk)
            self.assertEqual(mk, UPSTREAM_MAKEFILE)
            # Diagnostics enhancement still applies cleanly if absent.
            self.assertIn("bwmap_check_control", diag)

    def test_upstream_with_xgpon_stock_bwmap_skips_xgpon_but_sets_modparams(self) -> None:
        regs_with_stock = UPSTREAM_REGS_H.replace(
            "#define AIROHA_XGPON_BWM_O2349_CONTINUOUS_GRANT     BIT(17)",
            "#define AIROHA_XGPON_BWM_O2349_CONTINUOUS_GRANT     BIT(17)\n"
            "#define AIROHA_XGPON_BWM_CHK_CTRL_STOCK 0x00820000",
        )
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(
                Path(tmp),
                regs_h=regs_with_stock,
                xgpon_c=UPSTREAM_PARAM_FIX_XGPON_C,
            )

            rc, _, err = _run_main(patch_xpon, [str(pkg)])
            self.assertEqual(rc, 0, err)

            xgpon = (pkg / "src" / "airoha-xpon-xgpon.c").read_text(encoding="utf-8")
            mk = (pkg / "Makefile").read_text(encoding="utf-8")

            self.assertEqual(xgpon, UPSTREAM_PARAM_FIX_XGPON_C)
            self.assertIn(
                "  MODPARAMS:=$(if $(CONFIG_TARGET_airoha_an7583),xgpon_stock_bwmap=1)",
                mk,
            )

    def test_existing_modparams_appended_cleanly(self) -> None:
        mk_with_existing = UPSTREAM_MAKEFILE.replace(
            "  AUTOLOAD:=$(call AutoProbe,airoha-xpon)\n",
            "  AUTOLOAD:=$(call AutoProbe,airoha-xpon)\n"
            "  MODPARAMS:=debug=1\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(Path(tmp), makefile=mk_with_existing)

            rc, _, err = _run_main(patch_xpon, [str(pkg)])
            self.assertEqual(rc, 0, err)

            mk = (pkg / "Makefile").read_text(encoding="utf-8")
            self.assertIn(
                "  MODPARAMS:=debug=1 $(if $(CONFIG_TARGET_airoha_an7583),xgpon_stock_bwmap=1)",
                mk,
            )

    def test_missing_anchor_fails_nonzero_without_partial_writes(self) -> None:
        broken_xgpon = UPSTREAM_XGPON_C.replace(
            "\tairoha_xgpon_write(xpon, AIROHA_XGPON_US_PROF_VLD, 0);\n", ""
        )
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(Path(tmp), xgpon_c=broken_xgpon)
            before = {
                p.relative_to(pkg): p.read_bytes()
                for p in pkg.rglob("*")
                if p.is_file()
            }

            rc, _, err = _run_main(patch_xpon, [str(pkg)])
            self.assertNotEqual(rc, 0)
            self.assertIn("AIROHA_XGPON_US_PROF_VLD", err)

            after = {
                p.relative_to(pkg): p.read_bytes()
                for p in pkg.rglob("*")
                if p.is_file()
            }
            self.assertEqual(before, after)

    def test_missing_diagnostics_anchor_fails_nonzero_without_partial_writes(self) -> None:
        broken_diag = UPSTREAM_DIAGNOSTICS_C.replace(
            '\t\t           "rx_error: 0x%08x\\n"\n', ""
        )
        with tempfile.TemporaryDirectory() as tmp:
            pkg = _write_pkg_tree(Path(tmp), diagnostics_c=broken_diag)
            before = {
                p.relative_to(pkg): p.read_bytes()
                for p in pkg.rglob("*")
                if p.is_file()
            }

            rc, _, err = _run_main(patch_xpon, [str(pkg)])
            self.assertNotEqual(rc, 0)
            self.assertIn("rx_error", err)

            after = {
                p.relative_to(pkg): p.read_bytes()
                for p in pkg.rglob("*")
                if p.is_file()
            }
            self.assertEqual(before, after)


class PatchLuciUpnpTests(unittest.TestCase):
    def test_unpatched_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ucode = Path(tmp) / "luci.upnp"
            ucode.write_text(UPSTREAM_LUCI_UPNP, encoding="utf-8", newline="\n")

            rc, out, err = _run_main(patch_upnp, [str(ucode)])
            self.assertEqual(rc, 0, err)
            self.assertIn("patched", out)
            patched = ucode.read_text(encoding="utf-8")
            self.assertIn("th dport ([0-9]+).* dnat ip to", patched)
            self.assertNotIn(b"\r\n", ucode.read_bytes())

            # Second run must be an idempotent no-op.
            rc2, out2, err2 = _run_main(patch_upnp, [str(ucode)])
            self.assertEqual(rc2, 0, err2)
            self.assertIn("skipped", out2)
            self.assertEqual(ucode.read_text(encoding="utf-8"), patched)

    def test_symlink_target_resolved_and_edited_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            real_file = Path(tmp) / "real_luci.upnp"
            link_file = Path(tmp) / "link_luci.upnp"
            real_file.write_text(UPSTREAM_LUCI_UPNP, encoding="utf-8", newline="\n")
            try:
                os.symlink(real_file, link_file)
            except OSError:
                # On Windows without symlink privilege, verify Path.resolve(strict=True)
                # redirects writes to the resolved target rather than link_file.
                with mock.patch.object(Path, "resolve", return_value=real_file) as mocked:
                    rc, _, err = _run_main(patch_upnp, [str(link_file)])
                    self.assertEqual(rc, 0, err)
                    mocked.assert_called_once_with(strict=True)
                self.assertFalse(link_file.exists())
                self.assertIn(
                    "th dport ([0-9]+).* dnat ip to",
                    real_file.read_text(encoding="utf-8"),
                )
                return

            rc, _, err = _run_main(patch_upnp, [str(link_file)])
            self.assertEqual(rc, 0, err)
            self.assertTrue(link_file.is_symlink())
            self.assertIn(
                "th dport ([0-9]+).* dnat ip to",
                real_file.read_text(encoding="utf-8"),
            )

    def test_missing_pattern_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ucode = Path(tmp) / "luci.upnp"
            ucode.write_text("let m = match(line, /unrelated/);\n", encoding="utf-8")

            rc, _, err = _run_main(patch_upnp, [str(ucode)])
            self.assertNotEqual(rc, 0)
            self.assertIn("ERROR:", err)


if __name__ == "__main__":
    unittest.main()
