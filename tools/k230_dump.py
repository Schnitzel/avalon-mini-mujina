#!/usr/bin/env python3
"""Read-only full dump of a K230's SPI-NAND over USB burn mode.

Uses the stock kburn loader that ships with k230-flash, but only ever sends
KBURN_CMD_DEV_PROBE, KBURN_CMD_DEV_GET_INFO and KBURN_CMD_READ_LBA. There is
no write or erase path in this file.

Usage (device held in burn mode: BOOT0 held while powering on, USB-C to Mac):
    k230_dump.py --out ../captures/mini3_nand.bin [--verify]

--verify reads the whole medium a second time and compares SHA-256.
"""

import argparse
import hashlib
import logging
import os
import struct
import sys
import time

from k230_flash import api
from k230_flash.burners import (
    CMD_FLAG_DEV_TO_HOST,
    HEADER_SIZE,
    KBURN_RESULT_OK,
    K230UBOOTBurner,
)
from k230_flash.usb_utils import (
    KBURN_USB_DEV_BROM,
    KBURN_USB_DEV_UBOOT,
    detect_device_type,
    find_device,
    init_device,
    release_device,
)
from k230_flash.constants import DEFAULT_LOADER_ADDRESS

KBURN_CMD_READ_LBA = 0x23
KBURN_CMD_READ_LBA_CHUNK = 0x24
PACKET_SIZE = 60
SEGMENT = 8 * 1024 * 1024  # bytes per READ_LBA request

log = logging.getLogger("k230_dump")


def pkt(cmd: int, data: bytes) -> bytes:
    return struct.pack("<HHH", cmd, 0, len(data)) + data.ljust(PACKET_SIZE - HEADER_SIZE, b"\0")


def parse(resp) -> tuple:
    resp = bytes(resp)
    cmd, result, size = struct.unpack("<HHH", resp[:HEADER_SIZE])
    return cmd, result, resp[HEADER_SIZE:HEADER_SIZE + size]


def read_segment(b: K230UBOOTBurner, offset: int, size: int, out) -> None:
    b.dev.write(b.ep_out, pkt(KBURN_CMD_READ_LBA, struct.pack("<QQ", offset, size)), timeout=5000)
    cmd, result, msg = parse(b.dev.read(b.ep_in, PACKET_SIZE, timeout=5000))
    if cmd != (KBURN_CMD_READ_LBA | CMD_FLAG_DEV_TO_HOST) or result != KBURN_RESULT_OK:
        raise RuntimeError(f"READ_LBA refused at 0x{offset:x}: cmd=0x{cmd:04x} result={result} msg={msg!r}")
    got = 0
    while got < size:
        want = min(b.in_chunk_size, size - got)
        cmd, result, data = parse(b.dev.read(b.ep_in, want + HEADER_SIZE, timeout=10000))
        if cmd != (KBURN_CMD_READ_LBA_CHUNK | CMD_FLAG_DEV_TO_HOST) or result != KBURN_RESULT_OK:
            raise RuntimeError(f"chunk error at 0x{offset + got:x}: cmd=0x{cmd:04x} result={result} msg={data!r}")
        if len(data) != want:
            raise RuntimeError(f"short chunk at 0x{offset + got:x}: {len(data)} != {want}")
        out(data)
        got += want
    cmd, result, msg = parse(b.dev.read(b.ep_in, PACKET_SIZE, timeout=5000))
    if result != KBURN_RESULT_OK:
        raise RuntimeError(f"READ end error at 0x{offset:x}: {msg!r}")


def dump(b: K230UBOOTBurner, capacity: int, path: str | None) -> str:
    h = hashlib.sha256()
    f = open(path, "wb") if path else None
    t0 = time.time()

    def sink(data):
        h.update(data)
        if f:
            f.write(data)

    for off in range(0, capacity, SEGMENT):
        read_segment(b, off, min(SEGMENT, capacity - off), sink)
        done = min(off + SEGMENT, capacity)
        rate = done / max(time.time() - t0, 1e-6) / 1e6
        print(f"  {done >> 20:4d}/{capacity >> 20} MiB  {rate:5.1f} MB/s", flush=True)
    print()
    if f:
        f.close()
    return h.hexdigest()


def connect(loader: str | None, wait: int):
    """Wait for the K230 in burn mode, boot `loader` from BootROM if given,
    probe SPI-NAND. Returns (dev, burner, capacity) or None."""
    print("waiting for K230 in burn mode (VID 29f1 PID 0230)...")
    deadline = time.time() + wait
    dev = None
    while time.time() < deadline:
        try:
            dev, port = find_device()
        except Exception:
            dev = None
        if dev is not None:
            # The device can vanish mid-check while it is being power-cycled;
            # treat any error here as "not ready yet" and keep polling.
            try:
                init_device(dev)
                stage = detect_device_type(dev)
                if not loader or stage == KBURN_USB_DEV_BROM:
                    break
                release_device(dev)  # an old loader is still running; wait for BootROM
            except Exception:
                pass
            dev = None
        time.sleep(0.5)
    if dev is None:
        print("no device found")
        return None
    print(f"found device, stage={'BootROM' if stage == KBURN_USB_DEV_BROM else 'loader' if stage == KBURN_USB_DEV_UBOOT else stage}")
    if stage == KBURN_USB_DEV_BROM:
        dev, port = api._boot_loader_and_wait(dev, port, "SPI_NAND", loader, DEFAULT_LOADER_ADDRESS, None)
        print(f"loader running ({loader or 'stock'})")
    elif loader:
        print("a loader is already running; power-cycle into BootROM (BOOT0) so the custom loader can be booted")
        return None

    b = K230UBOOTBurner(dev, "SPI_NAND")
    b.probe()
    cap = b.get_capacity()
    print(f"SPI-NAND: capacity {cap} bytes ({cap >> 20} MiB), block {b.blk_sz}, erase {b.erase_size}, "
          f"in_chunk {b.in_chunk_size}, out_chunk {b.out_chunk_size}, wp {b.wp}")
    return dev, b, cap


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--wait", type=int, default=120, help="seconds to wait for the device")
    ap.add_argument("--loader", help="custom loader to boot from BootROM (stock loader cannot read NAND)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)

    c = connect(args.loader, args.wait)
    if c is None:
        return 1
    dev, b, cap = c

    rc = 0
    print(f"pass 1 -> {args.out}")
    h1 = dump(b, cap, args.out)
    print(f"  sha256 {h1}")
    if args.verify:
        print(f"pass 2 (verify) -> {args.out}.pass2")
        h2 = dump(b, cap, args.out + ".pass2")
        print(f"  sha256 {h2}")
        if h1 == h2:
            os.remove(args.out + ".pass2")
            print("VERIFY OK: both passes identical")
        else:
            print("VERIFY MISMATCH: reads are not stable! kept .pass2 for comparison")
            rc = 2
    with open(args.out + ".sha256", "w") as fh:
        fh.write(f"{h1}  {args.out.split('/')[-1]}\n")
    release_device(dev)
    return rc


if __name__ == "__main__":
    sys.exit(main())
