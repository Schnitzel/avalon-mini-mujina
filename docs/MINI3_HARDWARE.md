# Avalon Mini 3 control board: hardware map

Derived from a verified full SPI-NAND dump of a stock unit
(`captures/mini3_nand_stock.bin`, firmware `Avalon_Mini3_release_2025022401`,
sha256 `6b8eac86229870475594ee43883159d010ea7a2c0ee124ab34c3381e325d4a58`),
the stock Linux and U-Boot device trees, and disassembly of the stock
`mm_miner`. Extraction scripts: `scripts/nand_map.py`; extracted artifacts in
`extract/` (device trees, kernel payload, rootfs/app UBI contents).

## SoC, memory, storage

- Kendryte K230 (U-Boot model `kendryte k230 mini3`, compatible `kendryte,k230_mini3`), 24 MHz crystal.
- 128 MiB DRAM. Linux gets `0x01200000 + 0x06dfe000` (~110 MiB); the rest is the RT-Smart core and shared memory.
- 256 MiB SPI-NAND on OSPI (IO14-IO19, **1.8 V bank**), 2 KiB pages, 128 KiB blocks.
  SOIC-8 package with 8 test pads around it (bottom left of the board).

## Flash layout (stock)

| Offset | Size | Label | Contents |
|---|---|---|---|
| 0x00000000 | 512K | uboot_spl_a | SPL (K230 header, type 0 = SHA-256 only, no signature) |
| 0x00080000 | 512K | uboot_spl_b | SPL copy |
| 0x00100000 | 2M | uboot_a | U-Boot 2022.10 (Feb 24 2025), uImage gzip |
| 0x00300000 | 2M | uboot_b | U-Boot copy |
| 0x00500000 | 512K | uboot_env_a | env: `bootdelay=0`, `bootcmd=k230_usb_up && k230_boot auto auto_boot`, `HW=M_MM1v1_X1`, `SW=MM319` |
| 0x00580000 | 512K | uboot_env_b | env copy |
| 0x00600000 | 4M | rtt | RT-Smart image for the second core (uImage multi, gzip) |
| 0x00a00000 | 8M | linux | uImage multi: [OpenSBI+Linux (deflate, nonstandard gzip method byte 9), 2 bytes, DTB] |
| 0x01200000 | 48M | rootfs_ubi | Buildroot rootfs (ubi0) |
| 0x04200000 | 12M | app_ubi | `/mntapp/release`: `linux/app/{mm_miner,cg_miner}`, `rtt/{asic_miner_e,rtt_decrypt}` |
| 0x0c800000 | 56M | data | `/data`: user config, logs (contains Wi-Fi/pool settings: private) |

No A/B copies of `rtt`/`linux` (unlike Canaan's newer SDK layout).

## Boot and access

- Boot ROM in BOOT0 mode prints `boot failed with exit code 12` (TXD0, ~230400 baud) and waits on USB0.
- USB0 (`usb-otg@91500000`) is the USB-A port; host mode in Linux (Wi-Fi dongle), device mode in the boot ROM.
  Burn path: USB-A port → A-to-C cable → C(f)-to-A(m) adapter → a USB-A host port.
- Stock Canaan kburn loader cannot read NAND (`mtd_read_medium` is a TODO); see
  `tools/loaders/kburn-spi-nand-read.patch` and `tools/k230_dump.py`.
- Console: UART0 TXD on IO38 at 115200 nominal (110592 actual). **RXD (IO39) is muxed as GPIO**,
  so the console ignores input in U-Boot and Linux. No getty, root password locked (`*`), no SSH.

## Pin mux (stock U-Boot DT)

Full table: `extract/mini3_pinmap.txt`. Relevant pins:

| Pin | Function | Use |
|---|---|---|
| IO3 / IO4 | UART1 TXD/RXD | header TXD1/RXD1 |
| IO7 | PWM2 | buzzer (`pwm-beeper`, 8 kHz) |
| IO8 | PWM3 | fan PWM (`mm_miner` `fan_init` uses pwmchip0 ch 3) |
| IO27 | PULSE_CNTR5 | fan tachometer (`/dev/timer5`) |
| IO11 / IO12 | I2C2 | accelerometer (Linux `/dev/i2c-2`) |
| IO36 / IO37 | I2C3 | hashboard MCU (Linux `/dev/i2c-3`) |
| IO60 / IO61 | I2C0 | PSU (Linux `/dev/i2c-0`) |
| IO29 | GPIO | set as output in `board_gpio_init` (power enable per mini3-mujina) |
| IO31 | GPIO | ASIC chain reset (owned by RT-Smart core) |
| IO32 / IO33 | UART3 TXD/RXD | ASIC chain (66 × A3197S), owned by RT-Smart core |
| IO34 | GPIO | hashboard MCU reset pulse (`mcu_reset`) |
| IO35 | I2S data | WS2812 LED matrix, 286 pixels (`/dev/ws2812`) |
| IO38 / IO39 | UART0 TXD / GPIO | console (RX disabled) |
| IO0, IO10, IO30 | GPIO | `gpio-keys` (BOOT0 doubles as a function key) |

## I2C devices (from `mm_miner`)

| Device | Linux bus | Address | Notes |
|---|---|---|---|
| PSU controller | i2c-0 (I2C0) | 0x2C | `power_*`; protocol matches Canaan Avalon_mm `power_i2c.h` (reg 0x00 version, 0x02 on/off, 0x05 error, 0x06/0x07 Vout, 0x08 Iout, 0x09 Pout, 0x12 Vout cmd) |
| Hashboard MCU | i2c-3 (I2C3) | 0x10 | `mcu_*`; firmware `Mini3_hb_v1.0`; temps, SN; reset via GPIO34 |
| Accelerometer | i2c-2 (I2C2) | tbd | WHO_AM_I reg 0x0F = 0x11 (SC7A20-class); `acclrm_is_upright` tip-over check |

### Confirmed on a live unit (2026-11-28, stock `mm_miner` stopped)

All reads are combined write-reg/read transactions (`i2ctransfer -y <bus> w1@<addr> <reg> r<n>`), as in
Canaan's `i2c_read()`. 16-bit values are little-endian.

PSU (i2c-0, 0x2C), read with the PSU off after `mm_miner` exited:

| Reg | Len | Read | Meaning | While mining (cgminer `PS[...]`) |
|---|---|---|---|---|
| 0x00 | 1 | 0xA1 | version | |
| 0x02 | 1 | 0x00 | on/off (0 = off) | 1 |
| 0x05 | 2 | 0 | error code | 0 |
| 0x06 | 2 | 1211 | 12 V input, 10 mV units (12.11 V) | ~1212 |
| 0x07 | 2 | 5 | hashboard Vout, 10 mV | ~2050-2094 (20.5-20.9 V) |
| 0x08 | 2 | 0 | Iout, A | 33-37 |
| 0x09 | 2 | 0 | Pout, W | 681-760 |
| 0x12 | 2 | 2096 | Vout command, 10 mV (20.96 V) | 2048-2096 |
| 0x30 | 1 | 0x06 | `PCMD_POWER_PIN_AC` | |

cgminer's `PS[err vin vout iout pout voutcmd poutwall]` field is these registers in that order.

Hashboard MCU (i2c-3, 0x10). The reply's first byte is the XOR of the remaining bytes:

| Reg | Len | Read | Meaning |
|---|---|---|---|
| 0x00 | 5 | `04 6d 68 01 00` | version "mh" 1.0 |
| 0x15 | 3 | `74 79 0d` | board-out temp, 12-bit two's complement × 0.0625 °C: 0xD79 decodes to -40 °C, so the sensor is probably absent or unused |
| 0x16 | 3 | `09 0a 03` | board-in temp: 0x30A = 48.6 °C just after stopping, then 41.9 °C |
| 0x20 | 40 | **hangs the MCU** | Avalon_mm's SN read. It timed out and the MCU held SCL low ("SCL is stuck low") until reset |

**MCU recovery:** pulse GPIO34 low for 100 ms, then drive it high (sysfs `direction` = `low`/`high`), exactly as
`mm_miner`'s `mcu_reset` does. A driver must detect the bus timeout and reset the MCU. A hung MCU is a plausible
cause of the intermittent "won't start" (SoftOFF reason 7, RSN_HASHMCU_ERR in Avalon_mm).

**Stopping `mm_miner`:** SIGTERM is safe. Its handler kills `cg_miner`, disconnects from the RT-Smart core, calls
`power_set_onoff(0)` (PSU off), and exits. It leaves `/dev/watchdog` armed ("watchdog did not stop!"), so start a
feeder at once: `watchdog -t 5 /dev/watchdog`.

Also: inlet NTC thermistor on ADC channel 0 (`shiheng,b57891s0103`, 10 kΩ pull-up),
K230 on-die temperature sensor (`tsensor@91107000`).

## Software stack (stock)

- `rcS` mounts app/data UBI, starts `sharefs` + `k_ipcm.ko` (shared FS/IPC with the RT-Smart core), then `mm_miner`.
- RT-Smart core runs `asic_miner` (shipped encrypted as `asic_miner_e`, decrypted at boot by `rtt_decrypt`).
- Linux side: `mm_miner` (PSU, MCU, fan, LEDs, buttons, BLE, watchdog) and `cg_miner` (stratum + API :4028).

## ASIC chain from Linux (confirmed 2026-11-28)

**66 × A3197S enumerated from Linux** (`tools/a3197s/a3197s_enum.c`, run by `tools/a3197s/chain_test.sh`). The last
chip's UART_STATUS is `0x00068c41` (id 65, chip-last bit 10 set, ratio 209), identical to the stock RTOS log. Chip 0
reads `0x00068800`.

What it takes:

- **Linux DT** (`build/out/linux_mujina_8M.bin`, made by `scripts/k230_linux_part.py`): `serial@91403000` and
  `gpio31@9140b000` set to `okay`, plus alias `serial3`. Kernel and other images are byte-identical to stock.
- **Back to stock:** `fw_setenv bootcmd "k230_usb_up && k230_boot auto auto_boot"; rm /etc/mujina-chain; reboot`.
- **rcS switch:** if `/etc/mujina-chain` exists, `k_ipcm`/`sharefs` (which the RT-Smart core loads `asic_miner` through)
  and `mm_miner` are not started. The PSU is forced off and the fan set to 40 % first thing, because a warm reboot from
  stock mode leaves the PSU **on** with the chips running (seen: 202 W, 68 °C with no fan control).
- **Linux-only boot:** U-Boot env `bootcmd=k230_usb_up && k230_boot auto linux` (stock: `... auto auto_boot`) stops
  the RT-Smart core from starting. Without it, the RT-Smart side claims the UART3 PLIC line (19), and the Linux 8250
  driver never sees TX interrupts (`tx:0`). With it, `/dev/ttyS3` works normally.
- **UART clocks:** the stock DT says 50 MHz for every UART, but the real clock is **48 MHz** (SYSCTL `0x9110002C`, one
  3-bit divider per UART, reset /2). That is why the console runs at 110592 instead of 115200. UART3 is set to /1 =
  96 MHz in `rcS` (bits [11:9] = 0, bit 31 = write enable), and the mujina DT gives UART3 a matching 96 MHz
  fixed clock. Same scheme as Canaan's SDK (`uart3_core_clk_96m`). DLL=1 + DLF=4 gives exactly 4.8 Mbaud.
- **Verified:** 66 chips at 115200, broadcast baud command (divider 5), host to 4.8 Mbaud, last chip UART_STATUS
  `0x00002c41` (ratio 5), identical to the stock log.
- **Link format: 115200 8N2** (stock RT-Smart LCR = 0x07), CRC-8 framing as in Canaan's SDK `uart_pro.c`.
- **The chain is a ring:** every frame comes back on RX, so commands are echoed. Chips that are not in config mode
  forward the INIT frame unchanged (data 0). With the hashboard unpowered, nothing is echoed.
- **Reset/RI timing (GPIO31)**, captured from the stock RTOS with `tools/a3197s/pinsniff.c`:
  high from `asic_miner` start, so the chips power up held → PSU on → low for 1.0 ms → high → enumerate
  (about 1.5 s of config at 115200, then baud switch) → **low = work mode** for mining.
  Powering up with GPIO31 low or floating leaves the chips running, and they never accept INIT.
- **GPIO29** is driven low by stock `board_gpio_init` and is floating otherwise. It was set low for the successful
  run. Its role is unconfirmed (Avalon_mm calls pin 29 an MCU BSL line).
- **Power at 21.00 V, chips enumerated but idle:** about 7 A, 147 W, hashboard about 36 °C with the fan at 60 %.
- **IOMUX bit 31** reads back the pad input level. It works for IO31/IO33 (input-enabled), but not for IO32 (TXD),
  so `pinsniff` can see RX traffic but not TX.

## Hashing from Linux (confirmed 2026-11-28)

`tools/a3197s/hashtest/` links Canaan's SDK A3197S HAL (MIT, unmodified) with a Mini 3 `boardconf.h` and a small
osif shim. It runs the SDK `asic_miner` sequence and verifies every nonce with SHA-256d on its own headers. Sequence:
enumerate @115200 → `a3197s_config_asic` → baud cmd + host 4.8 Mbaud → PLL park 100 MHz (`pll0_update=0`) → target →
RI low (work mode) → PLL ramp, 20 MHz per 0.5 s (`pll0_update=1`, points f, f+20, f+40, f+60) → `mx2_reset` +
`config_coreregs` → versions + broadcast work → `enable_nonce_return` → per chip: read nonce FIFO, send new work,
30 ms cadence.

Result at **200 MHz, 21.00 V**, 40 s: **596 shares at diff 256, 0 HW errors, 66/66 chips, ~16.4 TH/s, 328 W**
(about 20 J/TH). Chips reached 31 °C and the hashboard 26 °C, with the fan at 90 %.

- Chip target: `target_h` = bits [223:192] of the share target (`0xffff0000 / diff`), `target_l` = [191:160].
- Nonce check, as in SDK `core_nonce.c`: nonce = `bswap32(n.nonce)`, version = `(base & ~mask) | (bswap32(n.version) & mask)`,
  ntime += `n.ntime`. Version-roll mask `0x1fffe000`, 8 VERSION words: 0, mask, then 1<<15 .. 1<<20.
- SDK `uart_apply_baud` sets 8N1; the test forces 8N2 to match stock. Untested whether 8N1 also works.
- Fan: PWM3 at 25 kHz, active-high. Tach on `/dev/timer5` (ioctl `_IOW('T',0x20,int)` sets a 1 s window, `read()` returns
  pulses): 99 pulses/s at 20 %, 137 at 50 %, 235 at 90 %. Pulses per revolution unconfirmed.

## mujina on the Mini 3 (2026-11-28)

The `avalon-mini3` branch of mujina lives in `mujina/`, based on upstream `e960d20`. New code:

- `asic/a3197s/`: the A3197S driver. It has framing/CRC, registers, PLL table and sequence, PVT, the work image,
  a blocking chain driver and a HashThread. `golden_test` checks the TX stream byte for byte against Canaan's C HAL
  (`tools/a3197s/golden`).
- `board/avalon_mini3.rs`: the board. It covers PSU and hashboard MCU, fan PWM and tach, GPIO29/31, a fan curve from
  chip temperature, and safety trips: power > 800 W, chip > 95 C, hashboard > 80 C, fan stall, PSU error or
  telemetry lost. A trip switches the PSU off directly.
- `peripheral/avalon_psu.rs`, `peripheral/avalon_hbmcu.rs`, `hw_trait/linux_i2c.rs` (i2c-dev),
  `transport/builtin.rs` (`MUJINA_BOARD=<type>`), and backplane/daemon hooks.
- `reqwest` uses rustls instead of OpenSSL, so the build cross-compiles statically.

Build: `build/mujina-cross` gives a static `riscv64gc-unknown-linux-musl` binary via cargo-zigbuild, with the libudev
stub from nano-mujina. Run on the board: `MUJINA_MINI3_FREQ=300 /root/mujina-run.sh [seconds]`. The wrapper always
switches the PSU off afterwards.

Measured with the dummy job source:

| freq | hashrate | power | chip max | HW errors |
|---|---|---|---|---|
| 200 MHz | 19-23 TH/s (2 min, scheduler estimate) | ~330 W | — | — |
| 300 MHz | 26.5-27.6 TH/s (4 min) | 480 W @ 21.01 V | 59 C | 0 of 5526 chip shares |

Not done yet: a real pool, starting at boot, a 4.8 Mbaud baud-ratio check, voltage tuning, a fan-curve review, and
frequencies above 300 MHz (stock runs about 486 MHz, about 40 TH/s, about 734 W).

## Front panel and intake sensor (from the stock firmware)

- **Intake temperature:** a 100 kΩ, B 3950 NTC to ground with a 10 kΩ pull-up to 1.8 V, on K230 ADC channel 0,
  read raw from `/sys/bus/iio/devices/iio:device0/in_voltage0_raw` (12 bit). The stock `mm_miner` converts it in
  `calc_temp(raw, 10000, 100000, 3950)`:
  V = raw·1.8/4096, R = 10k·V/(1.8−V), T = 1/(ln(R/100k)/3950 + 1/298.15) − 273.15. Raw ≥ 4094 means open.
  The device tree's `shiheng,b57891s0103` thermistor node is not what the firmware uses. Measured 22.3 °C at
  raw 3762 on the live unit.
- **Display:** a 22 × 13 WS2812 matrix, 286 pixels, on I2S + DMA (`canaan,i2s-ws2812`). `/dev/ws2812` takes one
  write of 286 × 3 bytes in **G, R, B** order. Stock uses FastLED_NeoMatrix(22, 13, type 3 = bottom | right | rows |
  progressive): pixel (x, y) from the top left is index (12 − y)·22 + (21 − x). Stock brightness is 100/255; text
  is the 3-pixel Picopixel font, scrolling.
- **Touch pads and keys:** `gpio_keys` (event2) reports KEY_UP on GPIO30, KEY_RIGHT on GPIO10, and KEY_LEFT on
  GPIO0 (BOOT0, on the controller board). `pmu_input` (event0, KEY_POWER and BTN_0..7) is opened by the stock
  `btn_detect` but never used: it handles only codes 103, 106 and 105. From `btn_scan_handle` and the
  `button_handle` jump table in `mm_miner`:
  - **KEY_UP (103) is tp1 "power":** click toggles the display, hold 2 s soft-off/on (callback codes 1, 2).
  - **KEY_RIGHT (106) is tp2 "function":** click is the next page, double click switches work mode (codes 5, 9).
  - **KEY_LEFT (105), BOOT0:** hold 5 s for a factory reset (code 10).
  - **Both pads held 2 s:** network setup (code 8).
  mujina uses the same two pads (`MUJINA_MINI3_KEY_TP1/TP2`) and logs every press at info level.
