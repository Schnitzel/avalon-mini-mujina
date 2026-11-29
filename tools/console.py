#!/usr/bin/env python3
"""Serial console bridge for the Avalon Mini 3 debug UART (TXD0/RXD0).

Logs everything the board prints to a file and forwards whatever is written
to a FIFO to the board, so a non-interactive agent can drive the console:

    console.py --spam            # run in background; spams keys to stop U-Boot
    printf 'printenv\r' > /tmp/mini3.fifo
    tail captures/console.log

--spam sends Ctrl-C and space every 20 ms until a U-Boot prompt ("=> ") or a
shell prompt shows up, or --spam-secs elapse. Use it, then power-cycle the
board, to try to break into U-Boot even with bootdelay=0.
"""

import argparse
import os
import sys
import threading
import time

import serial

PROMPTS = (b"=> ", b"# ", b"$ ", b"login:", b"K230#", b"msh />")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=None, help="serial device (default: first USB serial adapter)")
    ap.add_argument("--baud", type=int, default=110592)
    ap.add_argument("--log", default=os.path.join(os.path.dirname(__file__), "..", "captures", "console.log"))
    ap.add_argument("--fifo", default="/tmp/mini3.fifo")
    ap.add_argument("--spam", action="store_true")
    ap.add_argument("--spam-secs", type=float, default=120.0)
    args = ap.parse_args()
    if args.port is None:
        import glob
        ports = sorted(glob.glob("/dev/cu.usbserial-*") + glob.glob("/dev/ttyUSB*"))
        if not ports:
            raise SystemExit("no USB serial adapter found; pass --port")
        args.port = ports[0]

    ser = serial.Serial(args.port, args.baud, timeout=0.05)
    if not os.path.exists(args.fifo):
        os.mkfifo(args.fifo)
    log = open(args.log, "ab", buffering=0)
    log.write(f"\n==== console.py start {time.strftime('%Y-%m-%d %H:%M:%S')} baud={args.baud} ====\n".encode())

    stop = threading.Event()
    seen_prompt = threading.Event()
    tail = bytearray()

    def reader() -> None:
        while not stop.is_set():
            data = ser.read(4096)
            if data:
                log.write(data)
                tail.extend(data)
                del tail[:-256]
                if any(p in tail for p in PROMPTS):
                    seen_prompt.set()

    def fifo_writer() -> None:
        while not stop.is_set():
            with open(args.fifo, "rb") as f:  # blocks until a writer opens it
                for chunk in iter(lambda: f.read(1024), b""):
                    ser.write(chunk)
                    ser.flush()

    threading.Thread(target=reader, daemon=True).start()
    threading.Thread(target=fifo_writer, daemon=True).start()

    if args.spam:
        deadline = time.time() + args.spam_secs
        log.write(b"\n==== spamming Ctrl-C/space to stop autoboot ====\n")
        while time.time() < deadline and not seen_prompt.is_set():
            ser.write(b"\x03 ")
            time.sleep(0.02)
        log.write(b"\n==== spam stopped (prompt seen: %s) ====\n" % str(seen_prompt.is_set()).encode())

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        ser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
