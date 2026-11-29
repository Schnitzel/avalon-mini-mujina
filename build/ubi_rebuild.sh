#!/bin/bash
# Rebuild the Mini 3 rootfs UBI image from a tree, with the stock parameters
# reported by ubireader_utils_info. Usage: ubi_rebuild.sh <tree> <out.ubi>
set -euo pipefail
tree=$1; out=$2
tmp=$(mktemp -d)
mkfs.ubifs -r "$tree" -m 2048 -e 126976 -c 330 -x zlib -f 8 -k r5 -l 4 -j 5079040 -p 1 -o "$tmp/rootfs.ubifs" -F
cat > "$tmp/ubinize.ini" <<INI
[ubi_rootfs_part]
mode=ubi
image=$tmp/rootfs.ubifs
vol_type=dynamic
vol_id=0
vol_name=ubi_rootfs_part
vol_alignment=1
vol_size=43171840
INI
ubinize -o "$out" -p 131072 -m 2048 -s 2048 -O 2048 -x 1 -Q 1562010225 "$tmp/ubinize.ini"
rm -rf "$tmp"
