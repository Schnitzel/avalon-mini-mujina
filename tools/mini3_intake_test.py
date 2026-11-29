#!/usr/bin/env python3
"""Compare the Mini 3 intake sensor while mining and while idle.

Runs over Wi-Fi through mujina-ui only (no serial console needed):

  1. mining   - mining mode, sampled for --minutes
  2. idle     - heater mode with a 5 C target, so the thermostat switches the
                hashboard off (after its 5 min minimum on-time); sampled for
                --minutes once the chain is off
  3. restore  - the mode and heater target from before the test

Every 10 s it logs intake, chip, hashboard, power and fan to a CSV, and at the
end prints the mean intake of the last half of each phase. Keep a room
thermometer next to the intake and write its reading down in each phase: the
difference tells whether the sensor reads room air, and whether it reads
differently while the fan idles.

  tools/mini3_intake_test.py [--host 192.168.1.199] [--minutes 15] [--csv out.csv]
"""

import argparse
import csv
import json
import statistics
import sys
import time
import urllib.error
import urllib.request


def get(host, path):
    with urllib.request.urlopen(f"http://{host}{path}", timeout=10) as r:
        return json.load(r)


def put_board(host, board):
    req = urllib.request.Request(
        f"http://{host}/api/settings",
        data=json.dumps({"board": board}).encode(),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"settings {board} rejected: {e.code} {e.read()[:200]!r}") from e
    if not d.get("ok", True):
        raise RuntimeError(f"settings {board} rejected: {d}")
    return d


def sample(host):
    s = get(host, "/api/state")["snapshot"]
    b = s["boards"][0]
    t = {x["name"]: x["temperature_c"] for x in b["temperatures"]}
    p = b["powers"][0]["power_w"] if b["powers"] else None
    return {
        "time": time.strftime("%H:%M:%S"),
        "intake": t.get("intake"),
        "chip": t.get("chip-max"),
        "hashboard": t.get("hashboard"),
        "power_w": p,
        "fan_rpm": b["fans"][0]["rpm"] if b["fans"] else None,
        "active": b["threads"][0]["is_active"] if b["threads"] else False,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="192.168.1.199")
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--csv", default=f"intake_test_{time.strftime('%Y%m%d_%H%M')}.csv")
    a = ap.parse_args()

    before = {x["name"]: x["value"] for x in get(a.host, "/api/settings")["settings"]["board"]}
    restore = {k: before[k] for k in ("mode", "heater_target_c") if k in before}
    rows, out = [], open(a.csv, "w", newline="")
    w = csv.DictWriter(out, ["phase", "time", "intake", "chip", "hashboard", "power_w", "fan_rpm", "active"])
    w.writeheader()

    def record(phase, seconds, until=None):
        end = time.time() + seconds
        while time.time() < end:
            try:
                r = {"phase": phase, **sample(a.host)}
            except Exception as e:  # transient Wi-Fi or API restart
                print(f"  sample failed: {e}", file=sys.stderr)
                time.sleep(10)
                continue
            rows.append(r)
            w.writerow(r)
            out.flush()
            print(f"  {phase:7} {r['time']} intake {r['intake']} chip {r['chip']} "
                  f"P {r['power_w']} fan {r['fan_rpm']} active {r['active']}")
            if until and until(r):
                return True
            time.sleep(10)
        return False

    try:
        print("phase 1: mining")
        put_board(a.host, {"mode": 0})
        record("mining", a.minutes * 60)

        print("phase 2: heater mode, target 5 C; waiting for the hashboard to switch off")
        put_board(a.host, {"mode": 1, "heater_target_c": 5})
        if not record("wait", 15 * 60, until=lambda r: not r["active"] and (r["power_w"] or 0) < 50):
            print("hashboard did not switch off within 15 min; stopping", file=sys.stderr)
            return 1
        record("idle", a.minutes * 60)
    finally:
        print(f"restoring {restore}")
        put_board(a.host, restore)
        out.close()

    print(f"\nCSV: {a.csv}\nmean intake over the last half of each phase:")
    for phase in ("mining", "idle"):
        v = [r["intake"] for r in rows if r["phase"] == phase and r["intake"] is not None]
        v = v[len(v) // 2:]
        if v:
            print(f"  {phase:7} {statistics.mean(v):5.1f} C  (min {min(v):.1f}, max {max(v):.1f}, n={len(v)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
