#!/usr/bin/env python3
"""Check a Mini 3 NAND backup before flashing avalon-mini-mujina.

    tools/mini3_check_backup.py captures/mini3_nand_stock.bin

The image keeps the miner's own SPL and U-Boot and replaces the kernel, root
file system, app partition and U-Boot environment. This checks that the backup
is complete and that the boot partitions are the ones avalon-mini-mujina was
tested with (stock firmware Avalon_Mini3_release_2025022401):

  OK        everything matches: safe to flash
  UNTESTED  the backup is sound but the bootloader or firmware version differs:
            do not flash; open an issue with this output
  BAD       the backup is incomplete or corrupt: make it again

It also says whether the backup holds Wi-Fi settings (without printing
them). The firmware has no Wi-Fi setup of its own: a miner that was
never set up with Canaan's app boots without network access.
"""

import hashlib
import struct
import sys
import zlib

MiB = 1024 * 1024
# SHA-256 of the SPL and U-Boot payloads (K230 header) on the tested unit.
TESTED = {
    "uboot_spl": "6bfc92a23bac56d618ca9e04adb333ce468b45006212967acc00498688a39998",
    "uboot": "48a3d0be10965b0817f85089c019dfd83129b1cced0b23ec0cc455250698f07a",
}
TESTED_ENV = {b"HW": b"M_MM1v1_X1", b"SW": b"MM319"}
UBI = {"rootfs_ubi": 0x01200000, "app_ubi": 0x04200000, "data": 0x0C800000}


def k230_image(d, off):
    """Payload SHA-256 of a K230 boot image, or an error string."""
    if d[off:off + 4] != b"K230":
        return None, "no K230 header"
    length, crypt = struct.unpack_from("<II", d, off + 4)
    stored = d[off + 12:off + 44]
    if crypt != 0:
        return None, f"encrypted image (type {crypt})"
    if hashlib.sha256(d[off + 0x210:off + 0x210 + length]).digest() != stored:
        return None, "payload does not match its header hash"
    return stored.hex(), None


def env(d, off):
    region = d[off:off + 0x10000]
    crc = struct.unpack_from("<I", region)[0]
    if zlib.crc32(region[5:]) != crc:
        return None
    return dict(v.split(b"=", 1) for v in region[5:].split(b"\0\0")[0].split(b"\0") if b"=" in v)


def settings(data):
    """Report whether the data partition holds Wi-Fi settings, without their values.

    A plain search: the stock firmware's wpa_supplicant.conf was readable in
    the tested backups. A miss is a warning, not proof (UBIFS may compress it).
    """
    if b"network={" in data and b'ssid="' in data:
        print("SETTINGS  Wi-Fi: found")
    else:
        print("WARNING   Wi-Fi: no settings found. If the miner was never set up with Canaan's app,")
        print("          do that on the stock firmware first; this firmware can't set up Wi-Fi")


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    d = open(sys.argv[1], "rb").read()
    bad, untested = [], []
    if len(d) != 256 * MiB:
        bad.append(f"size {len(d)} bytes, expected 256 MiB")
    else:
        for name, off in (("uboot_spl", 0), ("uboot_spl", 0x80000), ("uboot", 0x100000), ("uboot", 0x300000)):
            sha, err = k230_image(d, off)
            if err:
                bad.append(f"{name} @0x{off:x}: {err}")
            elif sha != TESTED[name]:
                untested.append(f"{name} @0x{off:x}: version differs from the tested one ({sha[:16]})")
        for off in (0x500000, 0x580000):
            e = env(d, off)
            if e is None:
                bad.append(f"U-Boot environment @0x{off:x}: CRC mismatch")
                continue
            for k, v in TESTED_ENV.items():
                if e.get(k) != v:
                    untested.append(f"environment {k.decode()}={e.get(k, b'').decode()!r}, tested {v.decode()!r}")
        for name, off in UBI.items():
            if d[off:off + 4] != b"UBI#":
                bad.append(f"{name} @0x{off:x}: no UBI header")
        if set(d[0x0C800000:0x0C800000 + MiB]) == {0xFF}:
            bad.append("data partition is empty: the backup would not keep Wi-Fi settings")
        else:
            settings(d[UBI["data"]:])
    for m in bad:
        print("BAD      ", m)
    for m in dict.fromkeys(untested):
        print("UNTESTED ", m)
    if bad:
        print("result: BAD - make the backup again")
        return 1
    if untested:
        print("result: UNTESTED - do not flash; please open an issue with this output")
        return 2
    print("result: OK - backup complete, stock firmware matches the tested version")
    return 0


if __name__ == "__main__":
    sys.exit(main())
