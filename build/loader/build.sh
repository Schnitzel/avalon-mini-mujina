#!/bin/bash
# Build the USB burn loader that can also read SPI NAND, for tools/k230_dump.py.
#
#   build/loader/build.sh      -> tools/loaders/loader_spi_nand_read.bin
#
# Canaan's U-Boot (canmv-k230/u-boot, pinned) with
# tools/loaders/kburn-spi-nand-read.patch: NAND read-back in the kburn gadget,
# and the build fixes a current Debian cross compiler needs. Built in Docker
# from build/Dockerfile.uboot.
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
REV=a22d6316b89b461b475af17bc13b85ba5ab35729
SRC=$R/build/src/k230-uboot

if [ ! -d "$SRC/.git" ]; then
	git clone -q https://github.com/canmv-k230/u-boot.git "$SRC"
fi
git -C "$SRC" fetch -q origin "$REV" 2>/dev/null || true
git -C "$SRC" checkout -q -f "$REV"
git -C "$SRC" clean -qfdx
git -C "$SRC" apply "$R/tools/loaders/kburn-spi-nand-read.patch"

docker build -q -t k230-uboot-build -f "$R/build/Dockerfile.uboot" "$R/build" > /dev/null
docker run --rm -v "$SRC":/src -w /src -e CROSS_COMPILE=riscv64-linux-gnu- k230-uboot-build \
	bash -c 'make -s k230_burntool_spi_nand_defconfig && make -s -j"$(nproc)" 2>&1 | grep -E "error|Error" || true'
cp "$SRC/u-boot.bin" "$R/tools/loaders/loader_spi_nand_read.bin"
sha256sum "$R/tools/loaders/loader_spi_nand_read.bin" 2>/dev/null || shasum -a 256 "$R/tools/loaders/loader_spi_nand_read.bin"
