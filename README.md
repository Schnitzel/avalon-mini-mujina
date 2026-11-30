# avalon-mini-mujina

Open-source firmware for the **Canaan Avalon Mini 3**. [mujina](https://github.com/256foundation/mujina), the
256 Foundation's open-source Bitcoin miner, runs directly on the Mini 3's own K230 controller and drives its 66
A3197S chips from Linux. Canaan's closed miner is removed.

<p>
<img src="docs/display/mining-hashrate.png" width="24%" alt="Display: 28 TH">
<img src="docs/display/mining-power.png" width="24%" alt="Display: 483 W">
<img src="docs/display/heater-room.png" width="24%" alt="Display: heater, 21 °C room, heating bar">
<img src="docs/display/heater-target.png" width="24%" alt="Display: editing the heater target, 21.5">
</p>

- **Two modes:**
  - **Mining:** runs all the time at a set chip frequency.
  - **Heater:** a thermostat on the intake-air sensor that holds a room temperature you set and turns the hashboard
    off when the room is warm enough.
- **A readable front display:** large numbers, one value per page, instead of the stock scrolling text.
- **Both touch pads work:** pages, display on/off, pause, mode switch, and setting the heater target.
- **Web UI and API:** status, live logs, and pool and board settings, most of which apply without a restart.
- **SSH and scp** on the miner.
- **Safety trips in both modes:** the hashboard PSU is switched off on over-power, chip over 95 °C, hashboard over
  80 °C, a stalled fan, a PSU error or lost telemetry.
- **Keeps your setup:** the miner's existing Wi-Fi and pool settings carry over.

> **Installing with an AI agent?** Point it at [AGENTS.md](AGENTS.md): step-by-step instructions for agents,
> for a new miner as well as one that's already set up.

> **Status: beta, tested on one unit.** It has mined for a full night on one Mini 3 (stock firmware
> `Avalon_Mini3_release_2025022401`): about 28 TH/s at 483 W, accepted shares, almost no hardware errors. Testers:
> read [Known issues](#known-issues) first. Installing rewrites the miner's flash, so make the backup in step 1:
> it's your way back to stock. Use it at your own risk.

## Contents

- [How it works](#how-it-works)
- [What you need](#what-you-need)
- [Install](#install) and [known issues](#known-issues)
- [Using it](#using-it)
- [Performance](#performance)
- [Updating and going back to stock](#updating-and-going-back-to-stock)
- [Building from source](#building-from-source)
- [Repository layout](#repository-layout)

## How it works

The Mini 3's controller is a Kendryte K230, a dual-core RISC-V chip. The stock firmware splits the work:

- **Linux** runs the pool client, PSU, fan and UI.
- **An RT-Smart core** runs Canaan's encrypted `asic_miner`, which owns the chip UART.

This firmware never starts the second core. Linux owns the ASIC chain directly, the same approach as Canaan's own
newer [canaan_sdk_for_linux](https://github.com/Canaan-Creative/canaan_sdk_for_linux), and mujina drives it:

```
 pool ──stratum── mujina-minerd ─┬─ A3197S driver ── /dev/ttyS3 (UART3, 4.8 Mbaud) ── 66 × A3197S
   (Wi-Fi)        (Rust, static) ├─ PSU (I2C0) · hashboard MCU (I2C3) · fan PWM + tach
                                 ├─ intake NTC (ADC) · 22×13 LED matrix · touch pads
 browser ── :80 ── mujina-ui ────┘  (mujina API on localhost:7785)
```

| Flash partition | What changes |
|---|---|
| U-Boot environment | `bootcmd=… k230_boot auto linux`, so the RT-Smart core is never started |
| `linux` | Stock kernel. Its device tree enables UART3 and GPIO31 and gives UART3 the 96 MHz clock that 4.8 Mbaud needs |
| `rootfs_ubi` | Stock Buildroot system with a new `/etc/init.d/rcS`, Dropbear SSH, and a root password |
| `app_ubi` | Replaced: `mujina-minerd`, `mujina-ui` and the service script `start.sh` |
| SPL, U-Boot, `rtt`, `data` | Untouched. `data` keeps your Wi-Fi and pool settings |

At boot, `rcS` switches the hashboard PSU off, starts the fan, brings up Wi-Fi with the miner's existing settings,
starts SSH and runs `start.sh`. That script keeps the settings file `/data/mujina/mujina.env`, starts the web UI,
and supervises `mujina-minerd`. If mujina stops for any reason, the PSU is switched off.

The mujina side lives on the
[`avalon-mini3` branch of Schnitzel/mujina](https://github.com/Schnitzel/mujina/tree/avalon-mini3), in small commits
on top of upstream:

- the A3197S driver, tested byte for byte against Canaan's C HAL;
- the Mini 3 board;
- Linux I2C, the PSU and hashboard-MCU drivers;
- run-time frequency control;
- the settings API.

The web UI is [mujina-ui](https://github.com/RY3T/mujina-ui), `settings` branch.
[`docs/MINI3_HARDWARE.md`](docs/MINI3_HARDWARE.md) is the full hardware map: flash layout, pins, I2C registers,
chain timing, the front panel, and how each piece was found.

## What you need

- An **Avalon Mini 3** on stock firmware `Avalon_Mini3_release_2025022401`, already set up on Wi-Fi with Canaan's
  app. The firmware keeps that Wi-Fi; it has no Wi-Fi setup of its own yet. The backup check in step 2 tells you
  whether your miner's stock firmware is the tested one.
- **USB burn cable:** the Mini 3's USB-A port to your computer's USB-A port. That's a USB-A to USB-C cable plus a
  USB-C (female) to USB-A (male) adapter.
- **A computer** with Python 3 and git, on macOS or Linux.
- **From the [latest release](https://github.com/Schnitzel/avalon-mini-mujina/releases):**
  `avalon-mini-mujina-<version>.kdimg`, `loader_spi_nand_read.bin` and `SHA256SUMS`.

## Install

Set up the tools once:

```sh
git clone https://github.com/Schnitzel/avalon-mini-mujina.git && cd avalon-mini-mujina
python3 -m venv tools/venv
tools/venv/bin/pip install pyserial "git+https://github.com/kendryte/k230_flash_py@3cec8e2"
shasum -a 256 -c SHA256SUMS --ignore-missing     # in the folder with the downloads
```

To put the miner in **USB burn mode**:
1. Connect its USB-A port to the computer.
2. Unplug its power.
3. Hold **BOOT0** on the controller board while plugging the power back in, and let go once the power is in.

Don't hold BOOT0 on a miner that's running: on the stock firmware, holding it for 5 seconds is a factory reset,
which erases the Wi-Fi settings.

Check that the computer sees it: `ioreg -p IOUSB | grep "K230 USB Boot Device"` on macOS, `lsusb -d 29f1:0230`
on Linux.

### 1. Back up the miner's flash

In burn mode:

```sh
tools/venv/bin/python tools/k230_dump.py --loader <downloads>/loader_spi_nand_read.bin \
    --out captures/mini3_backup.bin --verify
```

This reads all 256 MiB twice and compares the reads.
- **Loader:** Canaan's own burn loader can't read flash; this one is their U-Boot with NAND read-back added (source:
  `tools/loaders/kburn-spi-nand-read.patch`, built by `build/loader/build.sh`).
- **Privacy:** the backup holds your Wi-Fi password and pool settings. Keep it private and never attach it to an
  issue; `captures/` is git-ignored.

### 2. Check the backup

```sh
tools/mini3_check_backup.py captures/mini3_backup.bin
```

| Result | What to do |
|---|---|
| `OK` | Go ahead. If it also warns that no Wi-Fi settings were found and the miner was never set up with Canaan's app, do that first: this firmware can't set up Wi-Fi |
| `UNTESTED` | Your miner's bootloader or stock firmware differs from the tested one. Don't flash; open an issue with the output |
| `BAD` | Make the backup again |

### 3. Flash it

Unplug, then enter burn mode again. Then:

```sh
tools/venv/bin/k230-flash -m SPI_NAND <downloads>/avalon-mini-mujina-<version>.kdimg
```

The image writes only the U-Boot environment, `linux`, `rootfs_ubi` and `app_ubi`. Your Wi-Fi and pool settings in
`data` stay.

### 4. First boot

Unplug the USB cable and power-cycle the miner normally, without BOOT0. On first boot:
- `start.sh` copies the pool URL, user and password from the stock settings into `/data/mujina/mujina.env`;
- the fan spins up and the chain starts;
- the display shows the mujina logo while the chips start, then the hash rate within about a minute.

Find the miner's IP address in your router, or use the same one as before. Open `http://<miner-ip>/` and check the
pool and worker under **Settings**. Then change the root password: `ssh root@<miner-ip>` (password `mujina`),
then `passwd`.

### Known issues

- **Tested on one unit only.** Other units, or ones from a later production batch, may behave differently. Please
  report what you see, including when it works.
- **Wi-Fi must already be set up** with Canaan's app on the stock firmware. A miner with no Wi-Fi settings boots
  without network access.
- **No stock pool settings:** if the miner never had a pool set, mining starts with an empty worker name. Set the
  pool in the web UI.
- **SSH uses a default password** (`mujina`) on your local network. Change it, or log in with a key.
- **Heater mode** depends on the intake sensor reading room air. It has run overnight on one unit, holding the
  room within about 1 °C, but its accuracy hasn't been checked against a reference thermometer or in other
  placements. At full heat some warm exhaust may reach the intake, so the room may read a little high.
- **Voltage and frequency settings** other than the default were measured on one unit only, so check
  [Performance](#performance) before changing them.

### Reporting a problem

```sh
ssh root@<miner-ip> mujina-report > report.txt
```

The report holds versions, settings without the pool password, hardware state and recent logs; Wi-Fi settings are
not included. Open an [issue](https://github.com/Schnitzel/avalon-mini-mujina/issues/new/choose) and attach it.

## Using it

### Web UI and settings

`http://<miner-ip>/` shows:
- **what the miner is doing:** mining, heating, warm enough (heater off), starting, paused, or stopped by a
  safety trip and why;
- **quick controls:** pause and resume, mining or heater mode, and the heater's room target;
- hash rate, power and J/TH, chip and room temperatures, fan speed and shares;
- **Settings** for the pool and the board settings below, with what each one does;
- live logs.

Changes made on the touch pads show up in the web UI within about 5 seconds.

Settings marked *live* apply within about 5 seconds. Pool settings and voltage restart mujina, and it
mines again within about a minute.

| Setting | Range | Default | Live | What it does |
|---|---|---|---|---|
| `mode` | mining, heater | mining | yes | Always on, or thermostat |
| `frequency_mhz` | 100–500 MHz, step 10 | 300 | yes | Chip frequency in mining mode |
| `heater_target_c` | 5–30 °C, step 0.5 | 21 | yes | Room temperature the heater holds |
| `heater_max_frequency_mhz` | 150–450 MHz, step 10 | 450 | yes | Heater at full heat |
| `heater_min_frequency_mhz` | 100–400 MHz, step 10 | 150 | yes | Lowest frequency the heater turns down to before it switches off |
| `display_brightness_pct` | 0–100 %, step 5 | 10 | yes | LED brightness; 0 turns the display off |
| `display_page_seconds` | 0–60 s | 8 | yes | Page rotation; 0 means pages change only on a touch |
| `voltage_cv` | 19.5–21.5 V, step 0.1 V | 2100 | no | Hashboard rail voltage in mining mode, in units of 10 mV (2100 = 21.0 V) |

The same settings are on the API, which the UI proxies:

```sh
curl http://<miner-ip>/api/settings
curl -X PUT -H 'Content-Type: application/json' \
     -d '{"board": {"mode": 1, "heater_target_c": 21.5}}' http://<miner-ip>/api/settings
curl -X PUT -H 'Content-Type: application/json' \
     -d '{"pool_url": "stratum+tcp://pool.256foundation.org:3333", "pool_user": "<npub or address>.<worker>"}' \
     http://<miner-ip>/api/settings
```

Choices such as `mode` are sent as their index: 0 is mining, 1 is heater. Everything is stored in
`/data/mujina/mujina.env`, which you can also edit over SSH.

### Heater mode

The intake-air sensor, a 100 kΩ NTC behind the front grille, measures the room. The thermostat:

| Room temperature | What the miner does |
|---|---|
| More than 0.5 °C below target | Full heat, at `heater_max_frequency_mhz` |
| Within ±0.5 °C of the target | Frequency scales down toward `heater_min_frequency_mhz` to hold it |
| More than 0.5 °C above target | Turns off: PSU off, fan mostly at idle. Restarts when the room falls 0.3 °C below target |

The hashboard voltage follows the frequency, without a restart: at full heat it runs at the highest tested point,
and as it turns down it drops to the lowest voltage that still carries the frequency, which is also the most
efficient. It raises the voltage before the frequency goes up and lowers it after the frequency has come down.

| Frequency | Voltage | Power (measured) |
|---|---|---|
| up to 250 MHz | 19.5 V | 300–330 W at 200–250 MHz |
| 260–300 MHz | 20.0 V | about 410 W at 300 MHz |
| 310–350 MHz | 20.5 V | about 505 W at 350 MHz |
| 360–400 MHz | 21.0 V | about 600 W at 400 MHz |
| 410–450 MHz | 21.5 V | about 700 W and 38 TH/s at 450 MHz |

While the hashboard is off, the intake sensor doesn't read the room: with the fan at idle, heat from the
hashboard, the controller and the PSU reaches it, and it reads 1–3 °C high. So the heater holds the room value it
measured while running. After it turns off, the fan runs at 50 % for 3 minutes to clear the warm air, and then
for 1 minute every 10 minutes; the reading at the end of each run becomes the new room value. The fan is quiet the
rest of the time.

It runs at least 5 minutes and stays off at least 3 minutes, so it doesn't cycle. If the sensor fails, it stops
heating. All safety trips stay active.

### Display and touch pads

Pages rotate every `display_page_seconds`. A dot row at the bottom shows which page is on. Colour shows state:
- **Chip temperature:** green below 70 °C, amber up to 85 °C, red above.
- **Room temperature in heater mode:** orange while heating, blue while idle.

| Mining | | | |
|---|---|---|---|
| ![](docs/display/mining-hashrate.png) hash rate, TH/s | ![](docs/display/mining-power.png) power, W | ![](docs/display/mining-chip.png) hottest chip | ![](docs/display/mining-room.png) room (intake) |

| Heater | | | |
|---|---|---|---|
| ![](docs/display/heater-room.png) room, with heating output as the bottom bar | ![](docs/display/heater-target-page.png) target | ![](docs/display/heater-idle.png) warm enough, off | ![](docs/display/heater-target.png) editing the target |

| States | | | |
|---|---|---|---|
| ![](docs/display/starting.png) chain starting | ![](docs/display/fault.png) safety trip (HOT, FAN, PWR, PSU) | ![](docs/display/mode-heat.png) mode switched | |

The two touch pads sit next to the display. Pad 1 is KEY_UP and pad 2 is KEY_RIGHT, the same as in the stock firmware.

| Pad | Click | Double click | Hold 2 s |
|---|---|---|---|
| 1 ("power") | Display on/off | | Pause / resume mining |
| 2 ("function") | Next page | Switch mining ↔ heater | Heater: edit the target |

While editing the target, pad 1 lowers it and pad 2 raises it by 0.5 °C. It saves after 5 seconds without a touch.
Changes made on the pads are saved to the settings file like changes from the web UI. Any touch wakes a display
that was switched off.

### SSH

```sh
ssh root@<miner-ip>                     # password: mujina, unless you set ROOT_PASSWORD
scp -O file root@<miner-ip>:/tmp/       # -O: Dropbear has no SFTP server
```

Change the password with `passwd`; a firmware update sets it back to `mujina`. Or log in with a key: put your
public key in `/data/dropbear/authorized_keys`, which survives firmware updates and is installed at boot. Host keys live in
`/data/dropbear`.

Useful on the miner:

```sh
tail -f /var/log/mujina-minerd.log      # mujina's log, kept under 4 MB in RAM
cat /data/mujina/mujina.env             # settings
i2ctransfer -f -y 0 w1@0x2c 0x02 r1     # PSU state: 0x00 = off
```

### Safety

Safety is handled at several levels:
- **mujina's board monitor** checks power, PSU status, chip and hashboard temperatures, and fan speed every second.
  A trip switches the PSU off directly over I2C and shows STOP on the display. Mining stays off until mujina
  restarts.
- **The service script** switches the PSU off whenever mujina exits.
- **At boot**, `rcS` switches it off before anything else, so a warm reboot can't leave the chips running.
- **The fan curve** follows the hottest chip: 40 % at 55 °C, rising to 100 % at 75 °C.

The power trip, the heater's off and on cycle, and the PSU-off paths were tested on the hardware. Over-temperature
and fan stall use the same trip path but haven't been forced on hardware.

## Performance

Measured on one Mini 3 with intake air at 20–23 °C. Hash rate is from the chips' own share counter over 8 minutes;
power is the PSU's hashboard reading. All points are in [`docs/PERFORMANCE.md`](docs/PERFORMANCE.md).

| Setting | Hash rate | Power | Efficiency | Hottest chip |
|---|---|---|---|---|
| 19.5 V, 250 MHz (most efficient) | 21.0 TH/s | 326 W | 15.5 J/TH | 52 °C |
| 20.0 V, 300 MHz | 26.3 TH/s | 412 W | 15.7 J/TH | 57 °C |
| **21.0 V, 300 MHz (default)** | **28.5 TH/s** | **487 W** | **17.1 J/TH** | **61 °C** |
| 21.0 V, 400 MHz | 35.1 TH/s | 600 W | 17.1 J/TH | 64 °C |
| 21.5 V, 450 MHz (most hash rate) | 38.2 TH/s | 703 W | 18.4 J/TH | 68 °C |

- **Lower voltage is more efficient,** but each voltage has a frequency ceiling. Above it, the hash rate stops
  rising while power keeps climbing.
- **At the default 21.0 V, 400 MHz is as efficient as 300 MHz** and gives 23 % more hash rate.
- **Hardware errors** stayed under 0.03 % everywhere.
- **For comparison,** the stock firmware's top mode is about 40 TH/s.

## Updating and going back to stock

- **New version:** flash the new release's `.kdimg` the same way. `data` is never written, so settings, Wi-Fi and
  SSH keys stay. The root password goes back to `mujina`. After [building from source](#building-from-source), you can also update only mujina and the web
  UI over Wi-Fi, without burn mode: `tools/mini3_update_app.sh <miner-ip> firmware/out/avalon-mini-mujina-<ver>-app_ubi.bin`.
- **Back to stock:** in burn mode, write the five changed partitions back from your backup. Each is read back
  and verified.

  ```sh
  tools/venv/bin/python tools/k230_write.py --loader <downloads>/loader_spi_nand_read.bin \
      --restore-stock --stock captures/mini3_backup.bin
  ```

  Single partitions work too: `--part linux --image <file>`. Flashing a Canaan stock image with their burning
  tool also gets you back. The one-session restore is new; until now, partitions were written one at a time.

## Building from source

Testers don't need this; the release has the image. Building needs Docker and a stock NAND backup, because Canaan's
kernel and root file system come from the backup.

```sh
build/build-all.sh captures/mini3_backup.bin 0.3.0
```

The script:
- fetches mujina and mujina-ui at the release's source tags (`SOURCE_REF=avalon-mini3` builds the development
  branches instead);
- cross-builds them and Dropbear as static riscv64 binaries;
- writes `firmware/out/avalon-mini-mujina-0.3.0.kdimg` and checks it with `k230-flash`'s own parser.

The root password defaults to `mujina`; set your own with `ROOT_PASSWORD=… build/build-all.sh …`. See
[`firmware/README.md`](firmware/README.md) for what each partition contains.

## Repository layout

| Path | What |
|---|---|
| `AGENTS.md` | Install, update and troubleshooting procedure for AI agents |
| `build/build-all.sh` | One-command build: sources, cross-builds, image |
| `firmware/` | Image builder (`build.sh`, `build-image.sh`, `kdimg.py`), `rootfs/rcS`, `app/mujina/start.sh` |
| `build/` | Docker builds: mujina cross-build (static riscv64 musl), Dropbear, UBI tools, the burn loader (`build/loader/build.sh`) |
| `docs/` | Hardware map, display renders, performance notes |
| `tools/k230_dump.py`, `tools/k230_write.py` | Back up / write SPI NAND over USB burn mode, verified by read-back |
| `tools/mini3_check_backup.py` | Check a backup before flashing: complete, and the tested stock bootloader |
| `tools/mini3_update_app.sh` | Update mujina and the web UI over SSH |
| `tools/mini3_status.sh`, `tools/mini3_monitor.py` | One-line status; overnight CSV log with alerts |
| `tools/mini3_sweep.py`, `tools/mini3_intake_test.py` | Frequency sweep; intake-sensor check, mining against idle |
| `tools/console.py`, `tools/mini3_run.sh`, `tools/mini3_push.py` | Serial console bridge and helpers, used during bring-up |
| `tools/a3197s/` | Chain bring-up tools and the golden-trace generator for mujina's tests |
| `scripts/` | Dump analysis, `linux` partition unpack/repack, logic-analyser helpers |

## Credits

- [256 Foundation / mujina](https://github.com/256foundation/mujina): the miner.
- [mujina-ui](https://github.com/RY3T/mujina-ui): the web UI.
- [Canaan canaan_sdk_for_linux](https://github.com/Canaan-Creative/canaan_sdk_for_linux) (MIT): the A3197S HAL. The
  mujina driver ports it and is tested against it byte for byte.
- [aadhi1014/nano-mujina](https://github.com/aadhi1014/nano-mujina) and mini3-mujina: earlier reverse engineering
  of the Nano 3S and Mini 3.
- [Dropbear](https://matt.ucc.asn.au/dropbear/dropbear.html): SSH.

License: GPL-3.0-or-later. See [NOTICE](NOTICE) for MIT-licensed parts.
