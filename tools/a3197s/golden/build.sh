#!/bin/bash
# Host build of the golden-trace generator (any Linux gcc). SDK at $SDK.
set -e
M=${SDK:-/sdk/apps/miner}
INC="-I../hashtest -I$M/osif -I$M/common/proto -I$M/common/util -I$M/common/sha -I$M/hal -I$M/hal/asic/a3197s -I$M/hal/board -I$M/hal/platform/linux -I$M/miner_core"
DEF='-DCORE_MINER_VERSION="g" -DCORE_MINER_SEMVER="0" -DMM_MINER_VERSION="g" -DASIC_MINER_VERSION="g"'
SRC="golden.c $M/hal/asic/a3197s/uart_pro.c $M/hal/asic/a3197s/a3197s_ops.c $M/hal/asic/a3197s/a3197s_config.c \
 $M/hal/asic/a3197s/a3197s_pll.c $M/hal/asic/a3197s/a3197s_pll_seq.c $M/hal/asic/a3197s/a3197s_cpm_table.c \
 $M/hal/asic/a3197s/a3197s_pvt.c $M/miner_core/driver_avalon.c $M/common/sha/sha256.c"
eval gcc -O1 -std=gnu11 -w $DEF $INC -o /tmp/golden $SRC -lm \
  -Wl,--wrap=open,--wrap=write,--wrap=read,--wrap=select,--wrap=ioctl,--wrap=usleep
/tmp/golden > a3197s_golden.txt
wc -l a3197s_golden.txt
