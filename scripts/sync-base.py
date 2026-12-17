#!/usr/bin/env python3
"""Sync package recipes except protected PonWrt components, then verify the APK manifest."""

import argparse
import json
import re
import subprocess
from pathlib import Path, PurePosixPath


# Manifest checks only. New recipes are discovered independently of this list.
CHECKS = {
    "libs/libpcap": "libpcap",
    "libs/libubox": "libubox",
    "libs/openssl": "libopenssl",
    "libs/uclient": "uclient-fetch",
    "network/ipv6/odhcp6c": "odhcp6c",
    "network/services/dnsmasq": "dnsmasq-full",
    "network/services/odhcpd": "odhcpd-ipv6only",
    "network/services/ppp": "ppp",
    "network/services/uhttpd": "uhttpd",
    "network/utils/iwinfo": "libiwinfo-data",
    "system/apk": "apk-openssl",
    "system/fstools": "fstools",
    "system/procd": "procd",
    "system/ubox": "ubox",
    "system/ubus": "ubus",
    "system/uci": "uci",
    "utils/busybox": "busybox",
    "utils/ucode": "ucode",
    "utils/util-linux": "mount-utils",
}

# Paths are relative to package/. Match complete subtrees, never partial names.
DENYLIST = {
    "base-files", "boot", "firmware", "kernel", "feeds", "libs/toolchain",
    "system/hardware-support", "system/mtd", "utils/mtd-utils", "utils/firmware-utils",
    "utils/nvram", "utils/zyxel-bootconfig",
    # Keep the wireless stack paired with PonWrt's mac80211 headers.
    "network/config/wifi-scripts", "network/services/hostapd",
}
HARDWARE = re.compile(r"(?:^|[/_-])(?:airoha|an758[13]|pon|xpon|gpon|epon|xgpon|xgspon)(?:$|[/_-])", re.I)
# Some kernel modules, e.g. fullconenat-nft, live under network/utils.
KERNEL_RULES = r"KernelPackage|KERNEL_MAKE|KERNEL_BUILD_DIR|PKG_BUILD_DEPENDS.*mac80211"
# The sole exception under base-files is needed by newer procd.
FUNCTIONS = "package/base-files/files/lib/functions.sh"
# These two recipes have coordinated PonWrt patches for bridge flow offload.
BRIDGE = {"package/network/config/firewall4", "package/network/config/netifd"}
REPORT = Path("userspace.json")


def git(*args):
    return subprocess.check_output(["git", *args], text=True, encoding="utf-8").strip()


def snapshot(revision):
    # Git lists trees before their children. Keep the outer recipe as one
    # unit, including src/Makefile, patches, modes and removed files.
    trees, recipes = {}, {}
    for entry in git("ls-tree", "-rzt", revision, "--", "package").split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        if meta.startswith("040000 "):
            trees[path] = meta
        elif path == FUNCTIONS and meta.startswith("100644 "):
            recipes[path] = meta
        elif path.endswith("/Makefile") and path != "package/Makefile":
            root = path.removesuffix("/Makefile")
            if not any(str(parent) in recipes for parent in PurePosixPath(root).parents):
                recipes[root] = trees[root]
    if FUNCTIONS not in recipes:
        raise ValueError(f"Missing or invalid {FUNCTIONS} at {revision}")

    matches = subprocess.run(
        ["git", "grep", "-lzE", KERNEL_RULES, revision, "--", "package/*/Makefile", "package/*.mk"],
        capture_output=True, text=True, encoding="utf-8",
    )
    if matches.returncode not in (0, 1):
        raise ValueError(f"Kernel recipe scan failed: {matches.stderr}")
    kernel = set()
    for match in matches.stdout.split("\0"):
        if match:
            path = PurePosixPath(match.split(":", 1)[1])
            kernel.update(str(parent) for parent in path.parents if str(parent) in recipes)
    return recipes, kernel


def plan(base, ponwrt, upstream, kernel=frozenset()):
    paths = base.keys() | ponwrt.keys() | upstream.keys()
    changed = {p for p in paths if upstream.get(p) not in (base.get(p), ponwrt.get(p))}
    custom = {p for p in paths if ponwrt.get(p) != base.get(p)}
    blocked = set(kernel)
    for path in paths:
        relative = path.removeprefix("package/")
        if path != FUNCTIONS and (HARDWARE.search(relative) or
                                  any(relative == d or relative.startswith(d + "/") for d in DENYLIST)):
            blocked.add(path)
    if custom & BRIDGE:
        blocked.update(BRIDGE)
    selected = changed - blocked
    if conflicts := selected & custom:
        raise ValueError(f"Review divergent PonWrt recipes before syncing: {sorted(conflicts)}")
    # A newly introduced parent Makefile must not absorb child recipes.
    for path in paths:
        if any(str(parent) in selected for parent in PurePosixPath(path).parents):
            raise ValueError(f"Review overlapping recipe roots at {path}")
    return sorted(selected), sorted(blocked & (changed | custom))


def check_shell_compatibility():
    functions = Path(FUNCTIONS).read_text(encoding="utf-8")
    procd = Path("package/system/procd/files/procd.sh").read_text(encoding="utf-8")
    if "path_normalize " in procd and "path_normalize()" not in functions:
        raise ValueError("procd requires path_normalize in lib/functions.sh")

    # Legacy PonWrt profiles only source /etc/profile.d. Keep that layout and
    # omit the migration hook that would remove the snippet we just installed.
    profile = Path("package/base-files/files/etc/profile").read_text(encoding="utf-8")
    recipe = Path("package/utils/busybox/Makefile")
    text = recipe.read_text(encoding="utf-8")
    if "/usr/lib/profile.d" in profile or "/usr/lib/profile.d" not in text:
        return False
    hook = "\t$(INSTALL_DATA) ./files/busybox.defaults $(1)/etc/uci-defaults/50-busybox\n"
    if text.count(hook) != 1 or text.count("$(1)/usr/lib/profile.d") != 2:
        raise ValueError("Review updated BusyBox profile migration for PonWrt")
    text = text.replace("$(1)/usr/lib/profile.d", "$(1)/etc/profile.d").replace(hook, "")
    recipe.write_text(text, encoding="utf-8", newline="\n")
    git("add", "--", str(recipe))
    return True


def version(recipe):
    # Only parse the simple release and git-date formats used by CHECKS.
    text = Path("package", recipe, "Makefile").read_text(encoding="utf-8")
    fields = dict(re.findall(r"^PKG_(\w+):?=([^\s]+)", text, re.M))
    if "SOURCE_DATE" in fields:
        value = fields["SOURCE_DATE"].replace("-", ".") + "~" + fields["SOURCE_VERSION"][:8]
    else:
        value = fields.get("UPSTREAM_VERSION") or fields["VERSION"]
    release = fields["RELEASE"]
    if not re.fullmatch(r"[\d.]+(?:~[0-9a-f]{8})?", value) or not release.isdigit():
        raise ValueError(f"Review unsupported version format in {recipe}: {value}-r{release}")
    return f"{value}-r{release}"


def sync(revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a full ImmortalWrt commit SHA")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Sync requires a clean PonWrt checkout")
    head = git("rev-parse", "HEAD")
    base = git("merge-base", head, revision)
    common, local, remote = (snapshot(ref) for ref in (base, head, revision))
    changed, protected = plan(common[0], local[0], remote[0], common[1] | local[1] | remote[1])
    if changed:
        # Replace whole recipes including removed patches. Leave HEAD on PonWrt.
        git("--literal-pathspecs", "restore", "--source", revision, "--staged", "--worktree", "--", *changed)
        git("--literal-pathspecs", "diff", "--cached", "--exit-code", revision, "--", *changed)
    legacy = check_shell_compatibility()
    report = {
        "ponwrt": head, "immortalwrt": revision, "merge_base": base,
        "updated": [p for p in changed if p in remote[0]],
        "removed": [p for p in changed if p not in remote[0]],
        "protected": protected, "legacy_busybox_profile": legacy,
        "expected": {name: version(path) for path, name in CHECKS.items()},
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(REPORT.read_text(encoding="utf-8"))


def verify(output):
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    manifests = list(output.glob("*.manifest"))
    if len(manifests) != 1:
        raise ValueError(f"Expected one firmware manifest in {output}")
    installed = dict(re.findall(r"^(\S+) - (\S+)$", manifests[0].read_text(encoding="utf-8"), re.M))
    for name in ("kernel", "kmod-airoha-xpon", "airoha-ponctl", "airoha-pond", "netifd", "firewall4"):
        if name not in installed:
            raise ValueError(f"Missing required package: {name}")
    for name, expected in report["expected"].items():
        suffix = r"\d*" if name.startswith("lib") else ""
        found = {n: v for n, v in installed.items() if re.fullmatch(re.escape(name) + suffix, n)}
        if list(found.values()) != [expected]:
            raise ValueError(f"Expected {name} {expected}, found {found}")
        # These libraries use the source date as the ABI suffix, unlike
        # libuci or libucode which keep a separately declared ABI.
        if name in ("libubox", "ubus"):
            abi = expected.split("~")[0].replace(".", "")
            libraries = ("libubox", "libblobmsg-json", "libjson-script") if name == "libubox" else ("libubus",)
            for library in libraries:
                if installed.get(library + abi) != expected:
                    raise ValueError(f"Missing matching ABI for {library}{abi} {expected}")
    (output / REPORT).write_bytes(REPORT.read_bytes())
    print(f"Verified userspace versions and PON packages in {manifests[0]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sync", "verify"))
    parser.add_argument("revision_or_output")
    args = parser.parse_args()
    try:
        if args.action == "sync":
            sync(args.revision_or_output)
        else:
            verify(Path(args.revision_or_output))
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Userspace {args.action} failed: {error}\n")
