#!/usr/bin/env python3
"""Write one whole partition of the Mini 3 SPI-NAND over USB burn mode, then
read it back and verify.

Only the partitions in PARTS can be written, and the image must be exactly
the partition's size (pad with 0xFF), so a write always erases the whole
partition and cannot spill into a neighbour. Boot partitions (SPL, U-Boot,
env) are deliberately not in the table.

Before writing, the partition is read and must match either the stock dump
(--stock) or the image itself (already written: nothing to do). Anything else
means the device is not in the state we think it is; --force overrides.

    k230_write.py --loader loaders/loader_spi_nand_read.bin \\
        --part rootfs_ubi --image ../build/out/rootfs_mod_48M.bin

Back to stock: write every partition the avalon-mini-mujina image changes
(uboot_env_a/b, linux, rootfs_ubi, app_ubi) back from the stock dump, in one
session:

    k230_write.py --restore-stock [--stock ../captures/mini3_nand_stock.bin]
"""

import argparse
import hashlib
import io
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from k230_dump import PACKET_SIZE, SEGMENT, connect, parse, pkt, read_segment  # noqa: E402
from k230_flash.burners import KBURN_RESULT_OK  # noqa: E402
from k230_flash.usb_utils import release_device  # noqa: E402

MiB = 1024 * 1024
PARTS = {  # name: (offset, size), from the stock device tree
    "uboot_env_a": (0x00500000, 512 * 1024),  # restore only, from the stock dump
    "uboot_env_b": (0x00580000, 512 * 1024),
    "rtt": (0x00600000, 4 * MiB),
    "linux": (0x00A00000, 8 * MiB),
    "rootfs_ubi": (0x01200000, 48 * MiB),
    "app_ubi": (0x04200000, 12 * MiB),
}


def read_range(b, offset: int, size: int) -> bytes:
    buf = io.BytesIO()
    for off in range(offset, offset + size, SEGMENT):
        read_segment(b, off, min(SEGMENT, offset + size - off), buf.write)
    return buf.getvalue()


KBURN_CMD_WRITE_LBA = 0x21
BLOCK = 128 * 1024


def write_range(b, offset: int, data: bytes) -> None:
    """WRITE_LBA as this loader's f_kburn implements it: a 16-byte <QQ offset,
    size> argument (the k230_flash library sends 32 bytes, which this loader
    rejects), then the data in exact 128 KiB transfers. Each transfer is
    erased + programmed as one block. No trailing zero-length packet: the
    gadget would parse it as a command from the stale buffer."""
    assert offset % BLOCK == 0 and len(data) % BLOCK == 0
    resp = 0x8000 | KBURN_CMD_WRITE_LBA
    b.dev.write(b.ep_out, pkt(KBURN_CMD_WRITE_LBA, struct.pack("<QQ", offset, len(data))), timeout=5000)
    cmd, result, msg = parse(b.dev.read(b.ep_in, PACKET_SIZE, timeout=5000))
    if cmd != resp or result != KBURN_RESULT_OK:
        raise RuntimeError(f"WRITE_LBA refused: cmd=0x{cmd:04x} result={result} msg={msg!r}")
    for i in range(0, len(data), BLOCK):
        b.dev.write(b.ep_out, data[i:i + BLOCK], timeout=15000)
        if (i // BLOCK) % 32 == 31:
            print(f"  {(i + BLOCK) >> 20:3d}/{len(data) >> 20} MiB", flush=True)
    cmd, result, msg = parse(b.dev.read(b.ep_in, PACKET_SIZE, timeout=30000))
    if cmd != resp or result != KBURN_RESULT_OK:
        raise RuntimeError(f"write failed: cmd=0x{cmd:04x} result={result} msg={msg!r}")
    print(f"  device: {msg.decode(errors='replace')}")


def sha(d: bytes) -> str:
    return hashlib.sha256(d).hexdigest()


RESTORE = ["uboot_env_a", "uboot_env_b", "linux", "rootfs_ubi", "app_ubi"]


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=sorted(PARTS))
    ap.add_argument("--image")
    ap.add_argument("--restore-stock", action="store_true",
                    help=f"write {', '.join(RESTORE)} back from the stock dump")
    ap.add_argument("--stock", default=os.path.join(here, "..", "captures", "mini3_nand_stock.bin"))
    ap.add_argument("--loader", default=os.path.join(here, "loaders", "loader_spi_nand_read.bin"))
    ap.add_argument("--wait", type=int, default=120)
    ap.add_argument("--force", action="store_true", help="write even if the partition matches neither stock nor image")
    args = ap.parse_args()
    if args.restore_stock == bool(args.part or args.image) or (args.part is None) != (args.image is None):
        ap.error("give either --part and --image, or --restore-stock")

    def stock_of(part):
        offset, size = PARTS[part]
        with open(args.stock, "rb") as f:
            f.seek(offset)
            d = f.read(size)
        assert len(d) == size, f"stock dump too short for {part}"
        return d

    # (part, image, stock, is_restore)
    jobs = []
    if args.restore_stock:
        jobs = [(p, stock_of(p), stock_of(p), True) for p in RESTORE]
    else:
        image = open(args.image, "rb").read()
        size = PARTS[args.part][1]
        if len(image) != size:
            print(f"image is {len(image)} bytes, partition {args.part} is {size}: pad it to the exact size")
            return 1
        jobs = [(args.part, image, stock_of(args.part), False)]
    for part, image, stock, _ in jobs:
        offset, size = PARTS[part]
        print(f"{part} @ 0x{offset:08x} +0x{size:x}")
        print(f"  image {sha(image)}  {'stock' if args.restore_stock else args.image}")
        print(f"  stock {sha(stock)}")

    c = connect(args.loader, args.wait)
    if c is None:
        return 1
    dev, b, cap = c
    if b.erase_size != BLOCK or b.blk_sz != 2048:
        # f_kburn erases+writes once per 128 KiB transfer; that is only safe
        # when the erase block is exactly 128 KiB.
        print(f"unexpected geometry: erase {b.erase_size} page {b.blk_sz}")
        return 1

    rc = 0
    for part, image, stock, restore in jobs:
        offset, size = PARTS[part]
        print(f"== {part}: reading current partition...")
        cur = read_range(b, offset, size)
        print(f"  now   {sha(cur)}")
        if cur == image:
            print("  already holds the image; nothing to write")
            continue
        if cur != stock and not restore and not args.force:
            print("  matches neither stock nor the image; refusing (use --force)")
            rc = 1
            break
        print(f"  writing {size >> 10} KiB (erase + program, one block per transfer)...")
        write_range(b, offset, image)
        print("  reading back...")
        back = read_range(b, offset, size)
        print(f"  back  {sha(back)}")
        if back != image:
            bad = next(i for i in range(0, size, 2048) if back[i:i + 2048] != image[i:i + 2048])
            print(f"  VERIFY FAILED: first differing page at partition offset 0x{bad:x}")
            rc = 2
            break
        print("  WRITE OK, read-back verified")
    release_device(dev)
    return rc


if __name__ == "__main__":
    sys.exit(main())
