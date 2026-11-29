# Firmware image

`build.sh` turns a stock Avalon Mini 3 NAND dump (`Avalon_Mini3_release_2025022401`,
from `tools/k230_dump.py`) and static riscv64 builds of `mujina-minerd` and
[`mujina-ui`](https://github.com/RY3T/mujina-ui) into a `.kdimg` for the K230
Burning Tool or `k230-flash`:

```sh
firmware/build.sh captures/mini3_nand_stock.bin mujina-minerd mujina-ui 0.1.0
tools/venv/bin/k230-flash -m SPI_NAND firmware/out/avalon-mini-mujina-0.1.0.kdimg
```

| Partition | Change |
|---|---|
| `uboot_env_a/b` | `bootcmd=k230_usb_up && k230_boot auto linux` (the RT-Smart core is not started) |
| `linux` | stock kernel, device tree with UART3 + GPIO31 enabled and a 96 MHz UART3 clock (`dt_mujina.py`) |
| `rootfs_ubi` | stock root file system with `rootfs/rcS` and a serial-console login (root password `mujina` unless `ROOT_PASSWORD` is set) |
| `app_ubi` | replaced: `mujina/` with `mujina-minerd`, `mujina-ui` and `start.sh` (Canaan's miner is removed) |
| SPL, U-Boot, `rtt`, `data` | untouched; `data` keeps the miner's Wi-Fi settings |

On first boot `start.sh` creates `/data/mujina/mujina.env` from the stock pool
settings (`/data/userconfig/cgminer.conf`), so a converted miner keeps its Wi-Fi
and its pool. The web UI is on port 80. mujina's API stays on localhost:7785.

To go back to stock, write the stock partitions from your dump with
`tools/k230_write.py`, or flash a stock image.
