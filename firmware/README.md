# Firmware image

`build.sh` turns a stock Avalon Mini 3 NAND dump (`Avalon_Mini3_release_2025022401`, from `tools/k230_dump.py`)
and static riscv64 builds of `mujina-minerd` and [`mujina-ui`](https://github.com/RY3T/mujina-ui) into a `.kdimg`
for the K230 Burning Tool or `k230-flash`. `build/build-all.sh` does the whole thing from source:

```sh
build/build-all.sh captures/mini3_nand_stock.bin 0.3.0
# or, with binaries you built yourself (Dropbear from build/dropbear/build.sh):
firmware/build.sh captures/mini3_nand_stock.bin mujina-minerd mujina-ui 0.3.0

tools/venv/bin/k230-flash -m SPI_NAND firmware/out/avalon-mini-mujina-0.3.0.kdimg
```

| Partition | Change |
|---|---|
| `uboot_env_a/b` | `bootcmd=k230_usb_up && k230_boot auto linux` (the RT-Smart core is not started) |
| `linux` | Stock kernel; device tree with UART3 and GPIO31 enabled and a 96 MHz UART3 clock (`dt_mujina.py`) |
| `rootfs_ubi` | Stock root file system with `rootfs/rcS`, static Dropbear (SSH, scp) and a root password (`mujina` unless `ROOT_PASSWORD` is set) |
| `app_ubi` | Replaced: `mujina/` with `mujina-minerd`, `mujina-ui` and `start.sh` (Canaan's miner is removed) |
| SPL, U-Boot, `rtt`, `data` | Untouched; `data` keeps the miner's Wi-Fi settings |

On first boot `start.sh` creates `/data/mujina/mujina.env` from the stock pool settings
(`/data/userconfig/cgminer.conf`), so a converted miner keeps its Wi-Fi and its pool. The web UI is on port 80;
mujina's API stays on localhost:7785. SSH host keys and `authorized_keys` live in `/data/dropbear`.

## Updating a running miner without USB

```sh
tools/mini3_update_app.sh <miner-ip> firmware/out/avalon-mini-mujina-<ver>-app_ubi.bin
```

This replaces the app partition (`mujina-minerd`, `mujina-ui`, `start.sh`) over SSH. Mining stops for about a
minute, and settings stay. It rewrites the whole volume with `ubiformat`, because the app partition is built
nearly full and UBIFS budgets writes uncompressed. **Copying a new binary over the old one fails with "No space
left" and leaves a truncated binary.**

To go back to stock, see `tools/k230_write.py --restore-stock`.
