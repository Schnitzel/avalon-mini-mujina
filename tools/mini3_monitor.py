#!/usr/bin/env python3
"""Log a Mini 3's health to CSV and print ALERT lines when something is off.

Every --interval seconds it reads mujina-ui's /api/state (hash rate, power,
temperatures, fan) and, with --ssh-key, the newest "A3197S chain status" line
from the miner's log over SSH (chip shares, hardware and link errors).

  tools/mini3_monitor.py --csv captures/night.csv [--ssh-key KEY] [--host IP]

Prints one status line every 10 samples and an ALERT line when:
  - the miner does not answer (3 times in a row),
  - the chain is not hashing while it should (mining mode, not paused),
  - the board reports a safety trip,
  - heater mode: still running more than 0.5 C above the target after its
    5 minute minimum run, or still off 0.3 C below it after its 3 minute
    minimum off time (both with a 2 minute grace),
  - a chip is above 85 C, the hashboard above 70 C or power above 750 W,
  - hardware errors exceed 0.5 % of chip shares in a sample interval,
  - the fan reports 0 rpm while hashing.
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

ANSI = re.compile(r"\x1b\[[0-9;]*m")
FIELD = re.compile(r"(\w+)=([^,\s]+)")


def get(host, path):
    with urllib.request.urlopen(f"http://{host}{path}", timeout=10) as r:
        return json.load(r)


def chain_status(host, key, known_hosts):
    """Fields of the newest A3197S chain status line, or None."""
    cmd = ["ssh", "-i", key, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
           "-o", "ConnectTimeout=8", "-o", f"UserKnownHostsFile={known_hosts}",
           "-o", "StrictHostKeyChecking=accept-new", f"root@{host}",
           "grep -A1 'A3197S chain status' /var/log/mujina-minerd.log | tail -2"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except subprocess.TimeoutExpired:
        return None
    lines = [ANSI.sub("", l) for l in out.splitlines()]
    if len(lines) < 2 or "chain status" not in lines[0]:
        return None
    f = dict(FIELD.findall(lines[1]))
    f["at"] = lines[0].split()[0]
    return f


def sample(host):
    s = get(host, "/api/state")["snapshot"]
    b = s["boards"][0]
    t = {x["name"]: x["temperature_c"] for x in b["temperatures"]}
    p = b["powers"][0] if b["powers"] else {}
    th = b["threads"][0] if b["threads"] else {}
    st = b.get("status") or {}
    return {
        "state": st.get("state"),
        "chip_mhz": st.get("frequency_mhz"),
        "want_mhz": st.get("target_frequency_mhz"),
        "output": (st.get("heater") or {}).get("output"),
        "target_c": (st.get("heater") or {}).get("target_c"),
        "status_mode": st.get("mode"),
        "hash_ths": round(th.get("hashrate", 0) / 1e12, 2),
        "pool_ths": round(s.get("hashrate", 0) / 1e12, 2),
        "active": th.get("is_active", False),
        "paused": s.get("paused", False),
        "power_w": p.get("power_w"),
        "volt_v": p.get("voltage_v"),
        "amps": p.get("current_a"),
        "intake_c": t.get("intake"),
        "chip_c": t.get("chip-max"),
        "board_c": t.get("hashboard"),
        "fan_rpm": b["fans"][0]["rpm"] if b["fans"] else None,
        "shares_submitted": s.get("shares_submitted"),
        "uptime_s": s.get("uptime_secs"),
    }


def board_settings(host):
    try:
        return {x["name"]: x["value"] for x in get(host, "/api/settings")["settings"]["board"]}
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default="192.168.1.199")
    ap.add_argument("--interval", type=float, default=30)
    ap.add_argument("--csv", required=True)
    ap.add_argument("--ssh-key")
    ap.add_argument("--known-hosts", default=os.path.expanduser("~/.ssh/known_hosts"))
    a = ap.parse_args()

    cols = ["time", "mode", "state", "freq_mhz", "chip_mhz", "want_mhz", "output", "target_c", "hash_ths", "pool_ths", "active", "paused", "power_w",
            "volt_v", "amps", "intake_c", "chip_c", "board_c", "fan_rpm", "shares_submitted",
            "uptime_s", "chip_shares", "hw", "link", "chain_ths"]
    new = not os.path.exists(a.csv)
    out = open(a.csv, "a", newline="")
    w = csv.DictWriter(out, cols, extrasaction="ignore")
    if new:
        w.writeheader()

    misses, n, prev, settings = 0, 0, None, {}
    since = {}  # condition -> first time seen
    while True:
        t0 = time.time()
        if n % 10 == 0:
            settings = board_settings(a.host) or settings
        try:
            r = sample(a.host)
            misses = 0
        except Exception as e:
            misses += 1
            if misses == 3:
                print(f"ALERT {time.strftime('%H:%M:%S')} miner not answering: {e}", flush=True)
            time.sleep(a.interval)
            continue
        r["time"] = time.strftime("%Y-%m-%d %H:%M:%S")
        r["mode"] = r.get("status_mode") or ("heater" if settings.get("mode") == 1 else "mining")
        r["freq_mhz"] = settings.get("frequency_mhz")
        cs = chain_status(a.host, a.ssh_key, a.known_hosts) if a.ssh_key else None
        if cs:
            r["chip_shares"] = int(cs.get("shares", 0))
            r["hw"] = int(cs.get("hw", 0))
            r["link"] = int(cs.get("link", 0))
            r["chain_ths"] = cs.get("hashrate")
        w.writerow(r)
        out.flush()

        alerts = []
        if r["mode"] == "mining" and not r["paused"] and not r["active"] and r["uptime_s"] and r["uptime_s"] > 180:
            alerts.append("chain not hashing in mining mode")
        if r["state"] == "fault":
            alerts.append("safety trip (state fault)")

        def held(cond, name, secs):
            """True once `cond` has held for `secs` seconds."""
            if not cond:
                since.pop(name, None)
                return False
            since.setdefault(name, t0)
            return t0 - since[name] >= secs

        room, tgt = r["intake_c"], r["target_c"]
        if r["mode"] == "heater" and room is not None and tgt is not None:
            if held(r["state"] == "running" and room > tgt + 0.5, "hot", 300 + 120):
                alerts.append(f"heater still running at {room:.2f} C, target {tgt}")
                since["hot"] = t0
            if held(r["state"] == "idle" and room < tgt - 0.3, "cold", 180 + 120):
                alerts.append(f"heater still off at {room:.2f} C, target {tgt}")
                since["cold"] = t0
        if held(r["state"] == "running" and not r["active"], "nohash", 180):
            alerts.append("state running but the chain is not hashing")
            since["nohash"] = t0
        if (r["chip_c"] or 0) > 85:
            alerts.append(f"chip {r['chip_c']:.1f} C")
        if (r["board_c"] or 0) > 70:
            alerts.append(f"hashboard {r['board_c']:.1f} C")
        if (r["power_w"] or 0) > 750:
            alerts.append(f"power {r['power_w']} W")
        if r["active"] and r["fan_rpm"] == 0:
            alerts.append("fan 0 rpm while hashing")
        if prev and cs and "chip_shares" in prev and r["chip_shares"] >= prev["chip_shares"]:
            ds, dh = r["chip_shares"] - prev["chip_shares"], r["hw"] - prev["hw"]
            if ds > 100 and dh / ds > 0.005:
                alerts.append(f"hardware errors {dh}/{ds} shares")
        for x in alerts:
            print(f"ALERT {time.strftime('%H:%M:%S')} {x}", flush=True)
        if n % 10 == 0:
            print(f"{r['time']} {r['mode']} {r['state']} {r['chip_mhz']} MHz {r['volt_v']} V {r['hash_ths']} TH/s {r['power_w']} W "
                  f"chip {r['chip_c']} board {r['board_c']} intake {r['intake_c']} fan {r['fan_rpm']} "
                  f"hw {r.get('hw')}", flush=True)
        if cs:
            prev = r
        n += 1
        time.sleep(max(1, a.interval - (time.time() - t0)))


if __name__ == "__main__":
    sys.exit(main())
