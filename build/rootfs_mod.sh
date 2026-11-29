#!/bin/bash
# Minimal changes to the stock Mini 3 rootfs for a root serial console.
# Usage: rootfs_mod.sh <tree> <root-password>
set -euo pipefail
R=$1; PW=$2
# 1. root password (sha256-crypt, same scheme the stock "avalon" user uses)
H=$(openssl passwd -5 "$PW")
sed -i "s|^root:\*:|root:$H:|" "$R/etc/shadow"
grep -q '^root:\$5\$' "$R/etc/shadow"
# 2. inittab: re-mux IO39 to UART0_RXD (stock muxes it as GPIO), then a getty on ttyS0
cp -p "$R/etc/inittab" "$R/etc/inittab.stock"
sed -i 's|^::sysinit:/etc/init.d/rcS$|# mujina-mod: IO39 -> UART0_RXD (SEL1, IE, PU, DS7, ST); stock DT leaves it as GPIO\n::sysinit:/sbin/devmem 0x9110509C 32 0x94F\n&|' "$R/etc/inittab"
sed -i 's|^#ttyS0::respawn:/sbin/getty -L ttyS0 115200 vt100 # GENERIC_SERIAL$|ttyS0::respawn:/sbin/getty -L ttyS0 115200 vt100|' "$R/etc/inittab"
grep -q '^ttyS0::respawn' "$R/etc/inittab"
grep -q '^::sysinit:/sbin/devmem 0x9110509C' "$R/etc/inittab"
# 3. marker
echo "mujina-mod 1: root serial console (stock rootfs Avalon_Mini3_release_2025022401)" > "$R/etc/mujina-mod"
chmod 644 "$R/etc/mujina-mod"
