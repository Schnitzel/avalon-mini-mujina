#!/usr/bin/env python3
"""Map a K230 SPI-NAND dump: non-empty regions, K230 image headers, payload types.

Extracts each K230-wrapped image (header: "K230", u32 len, u32 crypto type,
516 bytes of fields; payload = u32 version + image) to <outdir>/k230_<off>.bin
and verifies the SHA-256 of unencrypted (type 0) images.
"""

import hashlib
import os
import struct
import sys

BLK = 128 * 1024
HDR = 528
SIGS = {
    b"\x1f\x8b": "gzip",
    b"\xd0\x0d\xfe\xed": "FDT (device tree)",
    b"\x27\x05\x19\x56": "uImage",
    b"UBI#": "UBI",
    b"\x7fELF": "ELF",
    b"hsqs": "squashfs",
    b"\x31\x18\x10\x06": "UBIFS",
}


def kind(b: bytes) -> str:
    for sig, name in SIGS.items():
        if b.startswith(sig):
            return name
    return "data " + b[:8].hex()


def main() -> int:
    path, outdir = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    d = open(path, "rb").read()

    print("== non-empty regions (128 KiB blocks)")
    start = None
    for i in range(0, len(d) + BLK, BLK):
        empty = i >= len(d) or d[i:i + BLK] == b"\xff" * BLK
        if not empty and start is None:
            start = i
        if empty and start is not None:
            print(f"  0x{start:08x}-0x{i:08x} {(i - start) / 2**20:7.2f} MiB  starts with {kind(d[start:start + 8])}")
            start = None

    print("== K230 image headers")
    for off in range(0, len(d), 0x10000):
        if d[off:off + 4] != b"K230":
            continue
        ln, typ = struct.unpack_from("<II", d, off + 4)
        if ln == 0 or off + HDR + ln > len(d):
            continue
        payload = d[off + HDR:off + HDR + ln]
        ok = ""
        if typ == 0:
            ok = "sha256 OK" if hashlib.sha256(payload).digest() == d[off + 12:off + 44] else "sha256 MISMATCH"
        img = payload[4:]
        name = os.path.join(outdir, f"k230_{off:08x}.bin")
        open(name, "wb").write(img)
        print(f"  0x{off:08x}: len {ln:8d} type {typ} {ok:15s} payload {kind(img[:8])} -> {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
