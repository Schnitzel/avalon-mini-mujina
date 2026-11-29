#!/usr/bin/env python3
"""Unpack / repack the Mini 3 `linux` partition (8 MiB).

Layout: K230 header (magic, u32 len, u32 type 0, SHA-256 of payload, zeros to
528 bytes) + payload [u32 version, uImage multi (gzip OpenSBI+Linux, a 2-byte
placeholder, DTB)], zero-padded to 4 KiB, then 0xFF to the partition size.

    k230_linux_part.py unpack <partition.bin> <dir>      -> dir/img0..2.bin, dir/meta.bin
    k230_linux_part.py pack <dir> <out.bin> [--dtb new.dtb]
    k230_linux_part.py selftest <partition.bin>          -> unpack+pack must be byte-identical
"""

import hashlib
import os
import struct
import sys
import zlib

PART_SIZE = 8 * 1024 * 1024
HDR = 528


def unpack(part: bytes):
    assert part[:4] == b"K230"
    ln, typ = struct.unpack_from("<II", part, 4)
    assert typ == 0
    pl = part[HDR:HDR + ln]
    assert hashlib.sha256(pl).digest() == part[12:44], "K230 sha256 mismatch"
    assert part[44:HDR] == b"\0" * (HDR - 44)
    ver, u = pl[:4], pl[4:]
    magic, hcrc, _tm, size, *_ = struct.unpack(">IIIIIII", u[:28])
    assert magic == 0x27051956 and u[30] == 4, "not a multi-image uImage"
    h = bytearray(u[:64]); h[4:8] = b"\0" * 4
    assert zlib.crc32(bytes(h)) == hcrc
    assert zlib.crc32(u[64:64 + size]) == struct.unpack(">I", u[24:28])[0]
    sizes, o = [], 64
    while (s := struct.unpack_from(">I", u, o)[0]) != 0:
        sizes.append(s); o += 4
    o += 4
    imgs = []
    for s in sizes:
        imgs.append(u[o:o + s]); o += (s + 3) & ~3
    return ver, u[:64], imgs


def pack(ver: bytes, uhdr: bytes, imgs) -> bytes:
    body = b"".join(struct.pack(">I", len(i)) for i in imgs) + b"\0\0\0\0"
    for n, i in enumerate(imgs):
        body += i
        if n != len(imgs) - 1:  # the last image is not padded (matches mkimage)
            body += b"\0" * (((len(i) + 3) & ~3) - len(i))
    h = bytearray(uhdr)
    struct.pack_into(">I", h, 12, len(body))
    struct.pack_into(">I", h, 24, zlib.crc32(body))
    h[4:8] = b"\0" * 4
    struct.pack_into(">I", h, 4, zlib.crc32(bytes(h)))
    pl = ver + bytes(h) + body
    k = b"K230" + struct.pack("<II", len(pl), 0) + hashlib.sha256(pl).digest()
    k = k.ljust(HDR, b"\0") + pl
    k = k.ljust((len(k) + 4095) & ~4095, b"\0")
    assert len(k) <= PART_SIZE
    return k.ljust(PART_SIZE, b"\xff")


def main() -> int:
    cmd = sys.argv[1]
    if cmd == "selftest":
        part = open(sys.argv[2], "rb").read()
        assert len(part) == PART_SIZE
        ok = pack(*unpack(part)) == part
        print("selftest:", "byte-identical" if ok else "MISMATCH")
        return 0 if ok else 1
    if cmd == "unpack":
        ver, uhdr, imgs = unpack(open(sys.argv[2], "rb").read())
        os.makedirs(sys.argv[3], exist_ok=True)
        open(os.path.join(sys.argv[3], "meta.bin"), "wb").write(ver + uhdr)
        for n, i in enumerate(imgs):
            open(os.path.join(sys.argv[3], f"img{n}.bin"), "wb").write(i)
            print(f"img{n}: {len(i)} bytes")
        return 0
    if cmd == "pack":
        d, out = sys.argv[2], sys.argv[3]
        meta = open(os.path.join(d, "meta.bin"), "rb").read()
        imgs = [open(os.path.join(d, f"img{n}.bin"), "rb").read() for n in range(3)]
        if "--dtb" in sys.argv:
            imgs[2] = open(sys.argv[sys.argv.index("--dtb") + 1], "rb").read()
        part = pack(meta[:4], meta[4:68], imgs)
        unpack(part)  # re-verify everything we just wrote
        open(out, "wb").write(part)
        print(f"wrote {out}: sha256 {hashlib.sha256(part).hexdigest()}")
        return 0
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
