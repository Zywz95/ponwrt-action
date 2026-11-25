#!/usr/bin/env python3
"""Idempotently fix the luci-app-upnp nftables counter regex.

Follows symlinks (editing the resolved target file in place without replacing
the symlink itself) and exits non-zero if neither the legacy nor fixed pattern
is present.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

OLD_PATTERN = "th dport ([0-9]+) dnat ip to"
NEW_PATTERN = "th dport ([0-9]+).* dnat ip to"


class UpnpPatchError(RuntimeError):
    """Raised when the expected luci.upnp regex pattern cannot be found."""


def apply_patch(ucode_path: Path) -> str:
    try:
        target = ucode_path.resolve(strict=True)
    except FileNotFoundError as exc:
        raise UpnpPatchError(f"Target file not found: {ucode_path}") from exc

    if not target.is_file():
        raise UpnpPatchError(f"Target path is not a regular file: {target}")

    original = target.read_text(encoding="utf-8")

    if NEW_PATTERN in original:
        return "skipped (nftables counter regex already fixed)"

    count = original.count(OLD_PATTERN)
    if count != 1:
        raise UpnpPatchError(
            f"Expected exactly 1 occurrence of '{OLD_PATTERN}' in {target}, found {count}"
        )

    updated = original.replace(OLD_PATTERN, NEW_PATTERN, 1)
    target.write_text(updated, encoding="utf-8", newline="\n")
    return "patched (updated nftables counter regex)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently patch luci-app-upnp nftables counter regex."
    )
    parser.add_argument(
        "ucode_path",
        type=Path,
        help="Path to luci.upnp (e.g. package/feeds/luci/luci-app-upnp/root/usr/share/rpcd/ucode/luci.upnp)",
    )
    args = parser.parse_args(argv)

    try:
        status = apply_patch(args.ucode_path)
    except UpnpPatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"{args.ucode_path}: {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
