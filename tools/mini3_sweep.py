#!/usr/bin/env python3
"""Measure a Mini 3's hash rate, power and efficiency at several frequencies.

For each frequency it sets frequency_mhz through mujina-ui (applied live,
no restart), waits --settle seconds, then measures for --measure seconds:

  - hash rate from the chips' own share counter (the "A3197S chain status"
    log line, read over SSH): shares x chip difficulty x 2^32 / time, which
    is exact over a long window rather than an estimate,
  - hardware errors as a fraction of shares,
  - power, temperatures and fan speed from /api/state, averaged.

It stops early, and goes back to the frequency it found, if a chip passes
--max-chip-c, the hashboard --max-board-c, power --max-power-w, or hardware
errors pass --max-hw-pct. The original frequency is restored at the end.

  tools/mini3_sweep.py --ssh-key KEY --freqs 250,300,350 [--csv out.csv]
"""

import argparse
import csv
import statistics
import sys
import time

from mini3_monitor import board_settings, chain_status, sample, ANSI  # noqa: F401
from mini3_intake_test import put_board

CHIP_DIFF = 256
TWO32 = 4294967296


def hms(t):
    h, m, s = (int(x) for x in t.split(":"))
    return h * 3600 + m * 60 + s


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="192.168.1.199")
    ap.add_argument("--ssh-key", required=True)
    ap.add_argument("--known-hosts", default="~/.ssh/known_hosts")
    ap.add_argument("--freqs", required=True, help="comma-separated MHz")
    ap.add_argument("--settle", type=float, default=180)
    ap.add_argument("--measure", type=float, default=480)
    ap.add_argument("--max-chip-c", type=float, default=85)
    ap.add_argument("--max-board-c", type=float, default=70)
    ap.add_argument("--max-power-w", type=float, default=750)
    ap.add_argument("--max-hw-pct", type=float, default=1.0)
    ap.add_argument("--voltage-cv", type=int,
                    help="hashboard rail in 10 mV for this run (mujina restarts); restored at the end")
    ap.add_argument("--label", default="")
    ap.add_argument("--csv", default=f"sweep_{time.strftime('%Y%m%d_%H%M')}.csv")
    a = ap.parse_args()
    freqs = [int(f) for f in a.freqs.split(",")]

    def status():
        return chain_status(a.host, a.ssh_key, a.known_hosts)

    start = board_settings(a.host)
    original = start.get("frequency_mhz", 300)
    original_v = start.get("voltage_cv", 2100)

    def set_voltage(cv):
        """Set the rail voltage (mujina restarts) and wait until it hashes."""
        print(f"== voltage {cv / 100:.2f} V: restarting mujina", flush=True)
        put_board(a.host, {"voltage_cv": cv})
        time.sleep(20)
        end = time.time() + 300
        while time.time() < end:
            try:
                r = sample(a.host)
                if r["active"] and (r["uptime_s"] or 0) > 30:
                    return True
            except Exception:
                pass
            time.sleep(10)
        return False
    cols = ["label", "freq_mhz", "ths", "ths_per_ghz", "power_w", "j_per_th", "volt_v", "chip_c",
            "chip_c_max", "board_c", "intake_c", "fan_rpm", "hw", "shares", "hw_pct", "seconds", "stopped"]
    out = open(a.csv, "a", newline="")
    w = csv.DictWriter(out, cols)
    if out.tell() == 0:
        w.writeheader()
    results = []

    def unsafe(r):
        if (r["chip_c"] or 0) > a.max_chip_c:
            return f"chip {r['chip_c']:.1f} C"
        if (r["board_c"] or 0) > a.max_board_c:
            return f"hashboard {r['board_c']:.1f} C"
        if (r["power_w"] or 0) > a.max_power_w:
            return f"power {r['power_w']} W"
        return None

    def watch(seconds, samples):
        end = time.time() + seconds
        while time.time() < end:
            try:
                r = sample(a.host)
            except Exception as e:
                print(f"  sample failed: {e}", file=sys.stderr)
                time.sleep(15)
                continue
            if samples is not None:
                samples.append(r)
            why = unsafe(r)
            if why:
                return why
            time.sleep(15)
        return None

    try:
        if a.voltage_cv and a.voltage_cv != original_v and not set_voltage(a.voltage_cv):
            print("STOP: chain did not come back after the voltage change", flush=True)
            freqs = []
        for f in freqs:
            print(f"== {f} MHz: settling {a.settle:.0f} s", flush=True)
            put_board(a.host, {"frequency_mhz": f})
            why = watch(a.settle, None)
            s0 = status()
            samples = []
            if not why:
                print(f"   measuring {a.measure:.0f} s", flush=True)
                why = watch(a.measure, samples)
            s1 = status()
            row = {"label": a.label, "freq_mhz": f, "stopped": why or ""}
            if a.voltage_cv:
                row["label"] = a.label or f"{a.voltage_cv / 100:.2f}V"
            if s0 and s1 and samples:
                dt = hms(s1["at"]) - hms(s0["at"])
                dt += 86400 if dt < 0 else 0
                ds = int(s1["shares"]) - int(s0["shares"])
                dh = int(s1["hw"]) - int(s0["hw"])
                mean = lambda k: statistics.mean(x[k] for x in samples if x[k] is not None)
                ths = ds * CHIP_DIFF * TWO32 / dt / 1e12 if dt > 0 else 0
                p = mean("power_w")
                row.update({
                    "ths": round(ths, 2), "ths_per_ghz": round(ths / f * 1000, 2),
                    "power_w": round(p, 1), "j_per_th": round(p / ths, 2) if ths else None,
                    "volt_v": round(mean("volt_v"), 2), "chip_c": round(mean("chip_c"), 1),
                    "chip_c_max": round(max(x["chip_c"] for x in samples), 1),
                    "board_c": round(mean("board_c"), 1), "intake_c": round(mean("intake_c"), 1),
                    "fan_rpm": round(mean("fan_rpm")), "hw": dh, "shares": ds,
                    "hw_pct": round(100 * dh / (ds + dh), 3) if ds + dh else None, "seconds": dt,
                })
                if row["hw_pct"] and row["hw_pct"] > a.max_hw_pct:
                    why = row["stopped"] = f"hardware errors {row['hw_pct']} %"
            w.writerow(row)
            out.flush()
            results.append(row)
            print(f"   {row}", flush=True)
            if why:
                print(f"STOP at {f} MHz: {why}", flush=True)
                break
    finally:
        put_board(a.host, {"frequency_mhz": original})
        if a.voltage_cv and a.voltage_cv != original_v:
            set_voltage(original_v)
        print(f"restored {original} MHz, {original_v / 100:.2f} V", flush=True)

    print("\n| MHz | TH/s | W | J/TH | chip C (max) | board C | fan rpm | HW % |")
    print("|---|---|---|---|---|---|---|---|")
    for r in results:
        if r.get("ths") is not None:
            print(f"| {r['freq_mhz']} | {r['ths']} | {r['power_w']} | {r['j_per_th']} | "
                  f"{r['chip_c']} ({r['chip_c_max']}) | {r['board_c']} | {r['fan_rpm']} | {r['hw_pct']} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
