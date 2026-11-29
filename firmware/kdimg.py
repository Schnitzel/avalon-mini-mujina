#!/usr/bin/env python3
"""Write a K230 .kdimg (the K230 Burning Tool / k230-flash full-image format).

Layout, as k230_flash's kdimage.py parses it: a 512-byte header (magic,
CRC32 of the header with the CRC field zeroed, flag, version, partition
count, CRC32 of the partition table, image/chip/board info strings), a table
of 256-byte V1 partition entries (magic, offset, size, erase size, max size,
flag, content offset, content size, SHA-256 of the content, name), then the
contents. The burner pads each content to its partition size with 0xFF, so
every listed partition is rewritten in full.

    kdimg.py <out.kdimg> <image info> name:offset:size:file [...]
"""
import hashlib
import struct
import sys
import zlib

HDR_MAGIC = 0x27CB8F93
PART_MAGIC = 0x91DF6DA4
ERASE = 0x20000
ALIGN = 4096


def main() -> int:
    out, info, *specs = sys.argv[1:]
    parts = []
    for spec in specs:
        name, off, size, path = spec.split(":", 3)
        data = open(path, "rb").read()
        # The burner pads every partition with 0xFF, so trailing 0xFF need
        # not be stored (keep whole 2 KiB NAND pages).
        end = len(data.rstrip(b"\xff"))
        data = data[: (end + 2047) // 2048 * 2048]
        off, size = int(off, 0), int(size, 0)
        if len(data) > size:
            raise SystemExit(f"{name}: {len(data)} bytes > partition size {size}")
        parts.append((name, off, size, data))
    table_len = len(parts) * 256
    pos = (512 + table_len + ALIGN - 1) // ALIGN * ALIGN
    table = b""
    layout = []
    for name, off, size, data in parts:
        table += struct.pack("<8I32s32s", PART_MAGIC, off, size, ERASE, size, 0, pos, len(data),
                             hashlib.sha256(data).digest(), name.encode()).ljust(256, b"\0")
        layout.append((pos, data))
        pos = (pos + len(data) + ALIGN - 1) // ALIGN * ALIGN
    hdr = bytearray(struct.pack("<6I32s32s64s", HDR_MAGIC, 0, 0, 1, len(parts), zlib.crc32(table),
                                info.encode()[:32], b"K230", b"Canaan Avalon Mini 3").ljust(512, b"\0"))
    struct.pack_into("<I", hdr, 4, zlib.crc32(bytes(hdr)))
    with open(out, "wb") as f:
        f.write(hdr)
        f.write(table)
        for p, data in layout:
            f.seek(p)
            f.write(data)
    print(f"{out}: {len(parts)} partitions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
