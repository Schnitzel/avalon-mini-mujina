# AGENTS.md

Instructions for an AI agent helping someone install, update, use or remove **avalon-mini-mujina**: open-source
firmware for the Canaan Avalon Mini 3 that replaces Canaan's miner with
[mujina](https://github.com/256foundation/mujina). [README.md](README.md) is the human guide with the details; this
file is the procedure. If you are working on the code instead, skip to
[Working on this repository](#working-on-this-repository).

## Ground rules

- **The person does the physical steps; you run the commands.** Holding BOOT0, plugging power and the USB cable,
  and reading the front display all need the person. Ask, wait for their answer, and verify before continuing.
- **Confirm before anything that writes the miner's flash** (`k230-flash`, `k230_write.py`). Say what will be
  written and wait for a yes.
- **Never skip the backup and its check.** The backup is the only way back to stock. Flash only when
  `tools/mini3_check_backup.py` says `result: OK`.
- **Keep the backup private.** It holds the person's Wi-Fi password and pool settings. Never upload, attach, paste or
  commit it; `captures/` is git-ignored for that reason. The same goes for `/data/mujina/mujina.env` (pool password).
- **Status: beta, tested on one unit.** Tell the person, once, that this replaces the stock firmware and is used at
  their own risk.
- **Stay inside the documented setting ranges.** The settings API enforces them; don't edit `mujina.env` to get
  around it.
- **Run commands from the repository root**, and don't rely on `cd` carrying over between commands.

## Step 0: find out which case this is

Ask the person, and check where you can:

| Case | How to tell | Go to |
|---|---|---|
| **A. New, never set up.** Still in the box, or never joined to Wi-Fi with Canaan's app | The person says so; the stock display shows no IP address | [Case A](#case-a-a-new-miner-never-set-up) |
| **B. Running Canaan's stock firmware** and on the network | Stock scrolling-text display; it shows its IP address | [Case B](#case-b-switch-a-stock-miner-to-mujina) |
| **C. Already running avalon-mini-mujina** | Big-number display; `curl -s http://<miner-ip>/api/info` answers with JSON | [Case C](#case-c-update-avalon-mini-mujina) |

The miner must be an **Avalon Mini 3**. Other Canaan models (Nano 3, Nano 3S, …) are not supported; stop and say
so.

## Case A: a new miner, never set up

This firmware has **no Wi-Fi setup of its own**: it uses the Wi-Fi settings the stock firmware saved. So the miner
must first be set up the normal way, on Canaan's stock firmware.

1. Have the person unpack the miner, plug it in, and set it up with **Canaan's mobile app**, following the
   quick-start guide in the box: join it to their Wi-Fi. Setting a pool there is optional; it carries over, and it
   can also be set later in the web UI.
2. Confirm it worked: the miner's display shows its IP address, or the router lists it. Note the IP.
3. Ask the person **not** to install a stock firmware update from the app unless they need one: this firmware was
   tested with stock `Avalon_Mini3_release_2025022401`, and the backup check stops on other versions.
4. Continue with [Case B](#case-b-switch-a-stock-miner-to-mujina).

## Case B: switch a stock miner to mujina

### B1. Prepare the computer (macOS or Linux, Python 3, git)

```sh
git clone https://github.com/Schnitzel/avalon-mini-mujina.git && cd avalon-mini-mujina
python3 -m venv tools/venv
tools/venv/bin/pip install pyserial "git+https://github.com/kendryte/k230_flash_py@3cec8e2"
```

Find the newest release at https://github.com/Schnitzel/avalon-mini-mujina/releases (or
`gh release view -R Schnitzel/avalon-mini-mujina`). This file was written for 0.3.0; substitute the newest version
for `V` everywhere below. Download into `captures/release/` (git-ignored) and check the files:

```sh
V=0.3.0
mkdir -p captures/release
for f in avalon-mini-mujina-$V.kdimg loader_spi_nand_read.bin SHA256SUMS; do
  curl -fL -o "captures/release/$f" "https://github.com/Schnitzel/avalon-mini-mujina/releases/download/v$V/$f"
done
(cd captures/release && shasum -a 256 -c SHA256SUMS)    # Linux without shasum: sha256sum -c SHA256SUMS
```

Both files must report `OK`. The person needs a **USB burn cable**: the Mini 3's USB-A port to the computer. That's
a USB-A to USB-C cable plus a USB-C (female) to USB-A (male) adapter.

### B2. Put the miner in USB burn mode

Ask the person to:
1. connect the miner's USB-A port to the computer;
2. unplug the miner's power;
3. hold the **BOOT0** button on the controller board (it can be reached with the case closed) while plugging the
   power back in, and let go once the power is in.

Never have them hold BOOT0 on a miner that is already running: on the stock firmware, holding it for 5 seconds is a
**factory reset**, which erases the Wi-Fi settings this install depends on.

Check that the computer sees the miner in burn mode:

```sh
ioreg -p IOUSB | grep "K230 USB Boot Device"     # macOS
lsusb -d 29f1:0230                               # Linux
```

If it isn't there, have them check the cable and repeat with the cable connected before the power. On Linux, if
the tools can't open the device, run them with `sudo` or add a udev rule for `29f1:0230`.

Burn mode has to be entered again before **each** of B3 and B5, and before a restore. The tools wait up to 2
minutes for the device, so you can start the command first and then ask the person to enter burn mode. If a tool
says `a loader is already running`, have them enter burn mode again. The miner must not lose power while a write
runs.

### B3. Back up the flash

```sh
tools/venv/bin/python tools/k230_dump.py --loader captures/release/loader_spi_nand_read.bin \
    --out captures/mini3_backup.bin --verify
```

It reads all 256 MiB twice, which takes several minutes. It succeeded only if it prints
`VERIFY OK: both passes identical`. On `VERIFY MISMATCH` (exit code 2), run it again. Then delete `captures/mini3_backup.bin.pass2` if it exists, and tell the person to keep
`captures/mini3_backup.bin` somewhere safe and private: it's their way back to stock.

### B4. Check the backup

```sh
tools/mini3_check_backup.py captures/mini3_backup.bin
```

- **`result: OK` and `SETTINGS  Wi-Fi: found`:** continue.
- **`result: OK` with `WARNING   Wi-Fi: no settings found`:** ask whether the miner was set up with Canaan's app.
  - If not: power-cycle it normally (no BOOT0) and do [Case A](#case-a-a-new-miner-never-set-up) first, then make a
    new backup.
  - If they're sure it was: the check may have missed compressed settings. Continue, but tell them that if the
    miner has no network after flashing, you'll restore stock and set up Wi-Fi again.
- **`result: UNTESTED`:** **stop, don't flash.** The bootloader or stock firmware differs from the tested one. Help
  the person open an issue at https://github.com/Schnitzel/avalon-mini-mujina/issues with the checker's output
  (never the backup file).
- **`result: BAD` with `data partition is empty`:** the miner was never set up, or was factory reset. Do Case A.
- **`result: BAD`, anything else:** make the backup again (B2, B3).

### B5. Flash

Get the person's go-ahead, have them enter burn mode again (B2), then:

```sh
tools/venv/bin/k230-flash -m SPI_NAND captures/release/avalon-mini-mujina-$V.kdimg
```

It takes under a minute and ends with `固件写入完成` ("firmware written"). It writes the U-Boot environment,
`linux`, `rootfs_ubi` and `app_ubi`; the miner's own bootloader and the `data` partition (Wi-Fi and pool) are not
touched. If it fails partway, burn mode still works: enter it again and run the same command.

### B6. First boot and checks

Ask the person to unplug the USB cable and power-cycle the miner normally, without BOOT0. Within about a minute the
display scrolls the mujina logo while the chips start, then shows the hash rate.

**Find the IP.** Usually it's the same as before; otherwise check the router's client list, or scan the /24 (up to
about 4 minutes; adjust the prefix to the person's network):

```sh
for i in $(seq 1 254); do curl -s -m 1 "http://192.168.1.$i/api/info" | grep -q mujina_api_url && echo "192.168.1.$i"; done
```

**Check it**, about 2 minutes after boot:

```sh
ssh root@<miner-ip> cat /mntapp/mujina/VERSION    # the installed release, e.g. 0.3.0; password: mujina
curl -s http://<miner-ip>/api/state
curl -s http://<miner-ip>/api/settings
```

In `/api/state`, the values are under `.snapshot`:
- `.snapshot.boards[0].status.state` is `running`;
- `.snapshot.hashrate` is about `2.8e13` (28 TH/s) at the default 300 MHz;
- the `powers` entry named `hashboard` in `.snapshot.boards[0].powers` shows about 490 W;
- `.snapshot.shares_submitted` rises between two reads a minute apart.

In `/api/settings`, `.settings.pool` has `url`, `user` and `password_set`, and `.settings.board` lists each board
setting as `{name, value, min, max, step, live}`.

**Then:**
1. **Pool and worker.** The first boot copies the stock pool settings. If `.settings.pool.user` is empty or wrong,
   set it (see [Settings](#settings)).
2. **SSH access.** SSH is on, with the default password `mujina`. Change it with `ssh root@<miner-ip>` and then
   `passwd`. A new password lasts only until the next firmware update, which sets it back to `mujina`. For lasting
   access, add the person's public key to `/data/dropbear/authorized_keys` (`scp -O` to copy files; Dropbear has
   no SFTP). It survives updates and is installed at the next boot.
3. Show the person the web UI at `http://<miner-ip>/`.

## Case C: update avalon-mini-mujina

1. Check the installed version: `ssh root@<miner-ip> cat /mntapp/mujina/VERSION`. If it's already the newest
   release, there is nothing to do.
2. Prepare the computer and download the new release as in [B1](#b1-prepare-the-computer-macos-or-linux-python-3-git).
3. Burn mode (B2), then flash the new `.kdimg` (B5), with the person's go-ahead.
4. First boot and checks as in B6. Settings, Wi-Fi, pool and SSH keys are kept (`data` isn't written). The root
   password goes back to `mujina`: change it again, or rely on a key.

The backup from the original install is still the way back to stock; there's no need for a new one. A backup made
now would contain avalon-mini-mujina, not stock, so it can't restore stock.

## Settings

Through the web UI (`http://<miner-ip>/`, then **Settings**) or the API:

```sh
# Pool and worker. This restarts mujina; mining resumes within about a minute.
curl -s -X PUT -H 'Content-Type: application/json' \
  -d '{"pool_url": "stratum+tcp://<host>:<port>", "pool_user": "<address or account>.<worker>", "pool_password": "x"}' \
  http://<miner-ip>/api/settings

# Board settings. `mode` is an index: 0 = mining, 1 = heater.
curl -s -X PUT -H 'Content-Type: application/json' \
  -d '{"board": {"mode": 1, "heater_target_c": 21.5}}' http://<miner-ip>/api/settings
```

A rejected change still returns HTTP 200: check that the response has `"ok": true`, and read `error` if it doesn't.
The pool URL must start with `stratum+tcp://`, and the user can't contain spaces. Values must be on a step:

| Setting | Range | Step | Default | What it does |
|---|---|---|---|---|
| `mode` | 0 mining, 1 heater | 1 | 0 | Mine all the time, or act as a thermostat |
| `frequency_mhz` | 100–500 | 10 | 300 | Chip frequency in mining mode |
| `voltage_cv` | 1950–2150 (19.5–21.5 V) | 10 (0.1 V) | 2100 | Hashboard voltage in mining mode; restarts mujina |
| `heater_target_c` | 5–30 | 0.5 | 21 | Room temperature the heater holds |
| `heater_max_frequency_mhz` | 150–450 | 10 | 450 | Frequency at full heat; the voltage follows it |
| `heater_min_frequency_mhz` | 100–400 | 10 | 150 | Lowest frequency before the heater switches off |
| `display_brightness_pct` | 0–100 | 5 | 10 | 0 turns the display off |
| `display_page_seconds` | 0–60 | 1 | 8 | Page rotation; 0 = change only on a touch |

Measured operating points are in [docs/PERFORMANCE.md](docs/PERFORMANCE.md). The most efficient is 19.5 V /
250 MHz (about 21 TH/s, 326 W); the most hash rate is 21.5 V / 450 MHz (about 38 TH/s, 703 W). Explain the
trade-off before changing voltage or frequency.

**Pause and resume:** `curl -s -X POST http://<miner-ip>/api/control/pause` (and `/api/control/resume`), the web
UI's button, or hold touch pad 1 for 2 seconds. After a resume the hashboard powers up again and hashes within
about a minute.

## Troubleshooting

- **Collect a report** and read it before guessing: `ssh root@<miner-ip> mujina-report > report.txt`. It holds
  versions, settings without the pool password, hardware state and recent logs, and no Wi-Fi settings. Live log:
  `ssh root@<miner-ip> tail -f /var/log/mujina-minerd.log`.
- **No network after flashing:** the stock Wi-Fi settings were missing. Restore stock over USB (no network
  needed; see below), set up Wi-Fi with Canaan's app (Case A), then flash again.
- **The display shows STOP with HOT, FAN, PWR or PSU:** a safety trip switched the hashboard off; the reason is in
  the web UI and the log. Have the person check airflow and the fan before resuming. Don't raise limits.
- **Running but no hash rate, or rejected shares:** check the pool URL and user in `/api/settings`, and the log.
- **Burn-mode device not found:** see B2.
- File bugs at https://github.com/Schnitzel/avalon-mini-mujina/issues with the report attached.

## Going back to stock

This needs the backup from B3, made while the miner ran stock. Burn mode (B2), the person's go-ahead, then:

```sh
tools/venv/bin/python tools/k230_write.py --loader captures/release/loader_spi_nand_read.bin \
    --restore-stock --stock captures/mini3_backup.bin
```

It writes the five changed partitions back from the backup and reads each one back. Each must end with
`WRITE OK, read-back verified` or `already holds the image; nothing to write`. On `VERIFY FAILED`, enter burn mode
and run it again. Then a normal power-cycle boots Canaan's firmware with the person's Wi-Fi and pool as before.

## Working on this repository

- **Layout and build:** see [README.md](README.md#building-from-source) and its repository-layout table.
  `build/build-all.sh <stock backup> <version>` builds the image in Docker from the source tags.
- **The sources live elsewhere.**
  - The miner is on the
    [`avalon-mini3` branch of Schnitzel/mujina](https://github.com/Schnitzel/mujina/tree/avalon-mini3); the board
    code is in `mujina-miner/src/board/avalon_mini3/`.
  - The web UI is on the `settings` branch of [RY3T/mujina-ui](https://github.com/RY3T/mujina-ui).
  - Releases pin both with the tag `avalon-mini-mujina-v<version>`.
- **Quick update while developing:**
  `tools/mini3_update_app.sh <miner-ip> firmware/out/avalon-mini-mujina-<ver>-app_ubi.bin` replaces only mujina and
  the web UI over SSH. Never copy binaries into `/mntapp` in place: it's full.
- **Never commit** NAND dumps or anything in `captures/`, files extracted from Canaan's firmware (`extract/`), or
  credentials. Canaan's binaries are not ours to redistribute.
- **The safety code stays.** The PSU-off paths in `firmware/rootfs/rcS`, `firmware/app/mujina/start.sh` and
  mujina's board monitor must keep switching the hashboard off on any fault or exit.
- **Hardware details:** [docs/MINI3_HARDWARE.md](docs/MINI3_HARDWARE.md).
