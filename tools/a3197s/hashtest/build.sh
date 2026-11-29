#!/bin/bash
# Cross-build hashtest (static, riscv64) against the SDK A3197S HAL. Run in the k230-uboot-build image.
set -e
M=${SDK:-/sdk/apps/miner}
INC="-I. -I$M/osif -I$M/common/proto -I$M/common/util -I$M/common/sha -I$M/hal -I$M/hal/asic/a3197s -I$M/hal/board -I$M/hal/platform/linux -I$M/miner_core"
SRC="hashtest.c shim.c $M/hal/asic/a3197s/uart_pro.c $M/hal/asic/a3197s/a3197s_ops.c $M/hal/asic/a3197s/a3197s_config.c \
 $M/hal/asic/a3197s/a3197s_pll.c $M/hal/asic/a3197s/a3197s_pll_seq.c $M/hal/asic/a3197s/a3197s_cpm_table.c \
 $M/hal/asic/a3197s/a3197s_pvt.c $M/miner_core/driver_avalon.c $M/common/sha/sha256.c $M/hal/platform/linux/gpio_dev.c"
riscv64-linux-gnu-gcc -static -O2 -DCORE_MINER_VERSION=\"hashtest\" -DCORE_MINER_SEMVER=\"0\" -DMM_MINER_VERSION=\"hashtest\" -DASIC_MINER_VERSION=\"hashtest\" -Wall -Wno-unused-function -std=gnu11 $INC -o hashtest $SRC -lm
riscv64-linux-gnu-strip hashtest
ls -la hashtest
