#!/usr/bin/env python3
"""Copy a file to the Mini 3 over the serial console (console.py's FIFO).

gzip + base64, sent line by line into `base64 -d | gunzip` with echo off,
throttled to stay under the console's ~11 KB/s, then checked with sha256sum.

    mini3_push.py <local file> <remote path> [--mode 755]
"""

import argparse
import base64
import gzip
import hashlib
import os
import subprocess
import time

FIFO = "/tmp/mini3.fifo"
HERE = os.path.dirname(os.path.abspath(__file__))


def run(cmd: str, timeout: int = 20) -> str:
    return subprocess.run([os.path.join(HERE, "mini3_run.sh"), cmd, str(timeout)],
                          capture_output=True, text=True).stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--mode", default="644")
    a = ap.parse_args()
    data = open(a.src, "rb").read()
    want = hashlib.sha256(data).hexdigest()
    b64 = base64.encodebytes(gzip.compress(data, 9)).decode()
    lines = b64.splitlines()
    print(f"{a.src}: {len(data)} bytes, {len(b64)} base64 chars, {len(lines)} lines")
    with open(FIFO, "w") as f:
        f.write(f"stty -echo; base64 -d | gunzip > {a.dst}.part; stty echo\r")
        f.flush()
        time.sleep(0.5)
        t0 = time.time()
        for i in range(0, len(lines), 40):
            f.write("\r".join(lines[i:i + 40]) + "\r")
            f.flush()
            time.sleep(40 * 78 / 9000)  # ~9 KB/s
        f.write("\x04")
        f.flush()
    print(f"sent in {time.time() - t0:.0f} s")
    time.sleep(1)
    out = run(f"mv {a.dst}.part {a.dst} && chmod {a.mode} {a.dst} && sha256sum {a.dst}")
    ok = want in out
    print("sha256 OK" if ok else f"sha256 MISMATCH\n{out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
