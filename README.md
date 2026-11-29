# avalon-mini-mujina

Open-source firmware for the **Canaan Avalon Mini 3**: [mujina](https://github.com/256foundation/mujina)
running directly on the miner's own K230 controller, driving its 66 A3197S chips
from Linux.

> **Status: work in progress.** mujina mines on a Mini 3 at 300 MHz: about 27 TH/s,
> 480 W, no hardware errors, accepted shares on a pool. A flashable firmware image
> is not released yet. Everything here changes the miner's flash; keep a backup.

## How it works

The stock firmware splits the job across the K230's two cores. Linux runs the pool
client and the PSU, fan and UI, and an RT-Smart core runs Canaan's encrypted
`asic_miner` on the chip UART. Like Canaan's own newer
[canaan_sdk_for_linux](https://github.com/Canaan-Creative/canaan_sdk_for_linux),
this project drops the second core. Linux owns the chain directly, and mujina drives
it:

- **Kernel device tree:** UART3 and GPIO31 are enabled, and UART3 runs from a
  96 MHz clock, which 4.8 Mbaud needs. The kernel itself is stock.
  See `scripts/k230_linux_part.py`.
- **U-Boot:** `k230_boot auto linux` instead of `auto_boot`, so the RT-Smart core
  is never started and Linux gets the UART3 interrupt.
- **rcS:** in `mujina-chain` mode, Canaan's miner is not started. The PSU is switched
  off at boot, the fan starts, and Wi-Fi comes up from the miner's existing settings.
- **mujina:** the A3197S driver and the Avalon Mini 3 board live on the
  [`avalon-mini3` branch of Schnitzel/mujina](https://github.com/Schnitzel/mujina/tree/avalon-mini3).

[`docs/MINI3_HARDWARE.md`](docs/MINI3_HARDWARE.md) has the full hardware map: flash
layout, pins, I2C devices, PSU and hashboard-MCU registers, chain reset timing, UART
clocks, and every measurement so far.

## Layout

| Path | What |
|---|---|
| `docs/` | Hardware map and findings |
| `tools/k230_dump.py`, `tools/k230_write.py` | Back up / write the SPI NAND over USB burn mode (read-back verified) |
| `tools/loaders/` | Patch to Canaan's U-Boot burn loader, adding the NAND read-back that the stock loader lacks |
| `tools/console.py`, `tools/mini3_run.sh`, `tools/mini3_push.py` | Serial console bridge, run commands, copy files over the console |
| `tools/a3197s/` | Chain bring-up tools: enumeration, pin sampler, fan probe, a hashing test on Canaan's SDK HAL, and the golden-trace generator for mujina's tests |
| `scripts/` | Dump analysis, `linux` partition unpack/repack, logic-analyser helpers |
| `build/` | Docker builds: U-Boot loader, UBI rootfs rebuild, mujina cross-build (static riscv64 musl) |

## Back up first

Hold **BOOT0** while powering on. Connect the Mini 3's **USB-A** port to a computer
with an A-to-C cable plus a C(f)-to-A(m) adapter into a USB-A host port. Then:

```sh
python3 -m venv tools/venv && tools/venv/bin/pip install k230-flash pyserial
# build the read-capable loader (see tools/loaders/ and build/Dockerfile.uboot), then:
tools/venv/bin/python tools/k230_dump.py --loader tools/loaders/loader_spi_nand_read.bin \
    --out captures/mini3_nand_stock.bin --verify
```

The dump contains your Wi-Fi and pool settings. Keep it private (`captures/` is
git-ignored).

## Credits

- [256 Foundation / mujina](https://github.com/256foundation/mujina): the miner.
- [Canaan canaan_sdk_for_linux](https://github.com/Canaan-Creative/canaan_sdk_for_linux)
  (MIT): the A3197S HAL that mujina's driver ports and is tested against byte for byte.
- [aadhi1014/nano-mujina](https://github.com/aadhi1014/nano-mujina) and
  mini3-mujina: earlier reverse engineering of the Nano 3S and Mini 3.

License: GPL-3.0-or-later. See [NOTICE](NOTICE) for MIT-licensed parts.
