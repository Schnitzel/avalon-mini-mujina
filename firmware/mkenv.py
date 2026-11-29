#!/usr/bin/env python3
"""Rebuild a Mini 3 U-Boot environment partition with different variables.

The stock env (512 KiB partition, redundant pair uboot_env_a/b) is a 64 KiB
region: u32 CRC32 of the data, a flag byte, then NUL-separated key=value
pairs ending in a double NUL; the rest of the partition is 0xFF.

    mkenv.py <stock env partition> <out> key=value [key=value ...]
"""
import struct
import sys
import zlib

REGION = 0x10000
PART = 0x80000


def parse(part: bytes) -> dict:
    crc = struct.unpack_from("<I", part)[0]
    data = part[5:REGION]
    if zlib.crc32(data) != crc:
        raise SystemExit("stock env CRC mismatch")
    out = {}
    for kv in data.split(b"\0\0")[0].split(b"\0"):
        k, _, v = kv.decode().partition("=")
        out[k] = v
    return out


def build(env: dict, flag: int = 1) -> bytes:
    data = b"".join(f"{k}={v}".encode() + b"\0" for k, v in env.items()) + b"\0"
    data = data.ljust(REGION - 5, b"\0")
    region = struct.pack("<I", zlib.crc32(data)) + bytes([flag]) + data
    return region.ljust(PART, b"\xff")


def main() -> int:
    src, out, *sets = sys.argv[1:]
    env = parse(open(src, "rb").read())
    for s in sets:
        k, _, v = s.partition("=")
        env[k] = v
    img = build(env)
    assert parse(img) == env
    open(out, "wb").write(img)
    print(f"{out}: " + ", ".join(sets))
    return 0


if __name__ == "__main__":
    sys.exit(main())
