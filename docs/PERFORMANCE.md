# Avalon Mini 3 performance under mujina

Measured on one Mini 3 on 2026-11-28/29, in a garage with intake air at 20–23 °C, mining on
`pool.256foundation.org`. Each point was measured with `tools/mini3_sweep.py`:
- **Settle:** 2.5–3 minutes after the frequency change.
- **Window:** 8 minutes.
- **Hash rate:** from the chips' own share counter (chip difficulty 256, about 15,000 shares per point), so about
  ±1 %.
- **Power:** the PSU's output reading for the hashboard rail. It doesn't include the controller or the fan, so the
  wall draw is higher.

## Frequency at 21.0 V (the default voltage)

| Chip frequency | Hash rate | Power | Efficiency | GH/s per MHz | Hottest chip | Fan | Hardware errors |
|---|---|---|---|---|---|---|---|
| 250 MHz | 24.3 TH/s | 419 W | 17.2 J/TH | 97 | 58 °C | 3440 rpm | 0 |
| 300 MHz (default) | 28.5 TH/s | 487 W | 17.1 J/TH | 95 | 61 °C | 3920 rpm | 0 |
| 350 MHz | 31.6 TH/s | 548 W | 17.4 J/TH | 90 | 62 °C | 4420 rpm | 0.007 % |
| 380 MHz | 33.8 TH/s | 581 W | 17.2 J/TH | 89 | 63 °C | 4690 rpm | 0 |
| 400 MHz | 35.1 TH/s | 600 W | 17.1 J/TH | 88 | 64 °C | 4890 rpm | 0.006 % |
| 420 MHz | 35.9 TH/s | 621 W | 17.3 J/TH | 86 | 65 °C | 5050 rpm | 0 |
| 450 MHz | 35.9 TH/s | 642 W | 17.9 J/TH | 80 | 66 °C | 5220 rpm | 0.006 % |

- **Efficiency is nearly flat** from 250 to 420 MHz, at about 17.1–17.4 J/TH. At this voltage a large share of
  the power doesn't scale with frequency, so running slower saves little energy per terahash.
- **400 MHz is the best point at 21.0 V:** 23 % more hash rate than 300 MHz at the same efficiency, with chips at
  64 °C.
- **Above about 420 MHz the hash rate stops rising** and power keeps climbing. The hash rate per MHz falls
  steadily (97 → 80) with almost no hardware errors: chip cores that miss timing mostly return nothing rather than
  wrong nonces. Canaan's stock firmware is in the same range: about 40 TH/s at 486 MHz is about 82 GH/s per MHz.
- **Temperatures stay low throughout.** The fan curve keeps the hottest chip under 67 °C even at 642 W, far from
  the 95 °C trip.

## Chip-visit cadence

The A3197S driver visits one chip at a time and pauses between visits: 30 ms, Canaan's Nano 3S value. With 66 chips
a full pass takes about 2 s, so starved chips were a candidate cause of the fall-off. At 400 MHz:

| Cadence | Hash rate | Power |
|---|---|---|
| 30 ms (default) | 34.9 TH/s | 603 W |
| 15 ms | 34.7 TH/s | 604 W |
| 8 ms | 34.8 TH/s | 595 W |

No difference, so the fall-off is not work starvation. `MUJINA_MINI3_CADENCE_MS` stays at 30 ms, the lightest on
the CPU.

## Per-chip shares

mujina logs each chip's valid shares every 10 minutes, the `A3197S per-chip shares` line. I compared a 10-minute
window at 450 MHz with one at 300 MHz, both at 21.0 V:

| Window | Shares per chip, mean | Spread (sd) | Spread from chance alone |
|---|---|---|---|
| 450 MHz | 294 | 15.4 | 17.1 |
| 300 MHz | 232 | 15.3 | 15.2 |

- **No weak chips:** the spread between chips is what chance alone gives, and a chip's count in one window doesn't
  predict the other (correlation 0.09).
- **The loss is uniform:** going from 300 to 450 MHz (×1.5) raises every chip's shares by about ×1.27.
- **Per-chip frequency tuning would gain little** on this unit. Voltage is what moves the ceiling.
- **No lost nonces:** the driver counts nonces for work that has already left its ring (`stale` in the chain-status
  line), and that count stayed at 0.

## Voltage

The hashboard rail is `voltage_cv`: 19.50–21.50 V, applied by restarting mujina. Canaan's stock firmware commands
20.48–20.96 V.

| Rail | Frequency | Hash rate | Power | Efficiency | GH/s per MHz | Hottest chip | Hardware errors |
|---|---|---|---|---|---|---|---|
| 19.5 V | 200 MHz | 18.1 TH/s | 295 W | 16.3 J/TH | 91 | 50 °C | 0 |
| 19.5 V | 250 MHz | 21.0 TH/s | 326 W | **15.5 J/TH** | 84 | 52 °C | 0.011 % |
| 20.0 V | 250 MHz | 23.2 TH/s | 370 W | **16.0 J/TH** | 93 | 56 °C | 0 |
| 20.0 V | 300 MHz | 26.3 TH/s | 412 W | **15.7 J/TH** | 88 | 57 °C | 0 |
| 20.0 V | 350 MHz | 26.0 TH/s | 451 W | 17.4 J/TH | 74 | 59 °C | 0 |
| 20.5 V | 300 MHz | 26.8 TH/s | 451 W | 16.8 J/TH | 89 | 59 °C | 0.008 % |
| 20.5 V | 350 MHz | 30.4 TH/s | 505 W | 16.6 J/TH | 87 | 61 °C | 0.015 % |
| 20.5 V | 400 MHz | 31.9 TH/s | 540 W | 16.9 J/TH | 80 | 62 °C | 0 |
| 21.0 V | 300 MHz | 28.5 TH/s | 487 W | 17.1 J/TH | 95 | 61 °C | 0 |
| 21.0 V | 400 MHz | 35.1 TH/s | 600 W | 17.1 J/TH | 88 | 64 °C | 0.006 % |
| 21.5 V | 400 MHz | 35.4 TH/s | 645 W | 18.2 J/TH | 89 | 66 °C | 0 |
| 21.5 V | 450 MHz | **38.2 TH/s** | 703 W | 18.4 J/TH | 85 | 68 °C | 0.024 % |

- **Lower voltage is more efficient.** 19.5 V at 250 MHz is the best measured, at 15.5 J/TH: 9 % better than the
  default 17.1 J/TH. 20.0 V at 300 MHz is nearly as good, at 15.7 J/TH, and keeps 92 % of the default hash rate.
- **Each voltage has a frequency ceiling.** Past it, cores miss timing, the hash rate per MHz drops, and efficiency
  collapses. 20.0 V at 350 MHz hashes *less* than at 300 MHz. The ceiling is about 250 MHz at 19.5 V, 300 MHz at
  20.0 V, 350 MHz at 20.5 V, 400–420 MHz at 21.0 V, and 450 MHz or more at 21.5 V.
- **Very low frequencies lose efficiency again:** 200 MHz at 19.5 V is 16.3 J/TH, because the fixed part of the
  power stays.
- **The most hash rate** measured was 38.2 TH/s, at 21.5 V and 450 MHz, for 703 W. That's close to the stock
  firmware's top mode but 8 % less efficient than 21.0 V and 400 MHz.

## Recommended settings

| Goal | Voltage (`voltage_cv`) | Frequency | Hash rate | Power | Efficiency |
|---|---|---|---|---|---|
| Most efficient | 19.5 V (1950) | 250 MHz | 21.0 TH/s | 326 W | 15.5 J/TH |
| Efficient | 20.0 V (2000) | 300 MHz | 26.3 TH/s | 412 W | 15.7 J/TH |
| Default | 21.0 V (2100) | 300 MHz | 28.5 TH/s | 487 W | 17.1 J/TH |
| More hash rate, same efficiency | 21.0 V (2100) | 400 MHz | 35.1 TH/s | 600 W | 17.1 J/TH |
| Most hash rate | 21.5 V (2150) | 450 MHz | 38.2 TH/s | 703 W | 18.4 J/TH |

- **Heater mode:** every watt becomes heat either way, so lower voltage simply means more hashes for the same heat.
  It also lowers the maximum heat. The heater turns its frequency down toward `heater_min_frequency_mhz`, so pair a
  low voltage with a minimum at or below that voltage's ceiling.
- **Pick a frequency at or below the ceiling for your voltage:** going above it costs power for no hash rate.
- These are one unit's numbers. Chips vary, so check a new setting with `tools/mini3_sweep.py` before leaving it
  running.

All points are in `captures/sweep_20261128.csv` on the test machine. Reproduce them with:

```sh
tools/mini3_sweep.py --ssh-key <key> --freqs 250,300,350,400 [--voltage-cv 2000] --csv sweep.csv
```
