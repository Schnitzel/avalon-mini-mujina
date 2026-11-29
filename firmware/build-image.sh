#!/bin/bash
# Build an avalon-mini-mujina image from a stock Avalon Mini 3 NAND dump.
# Runs inside the k230-ubi container (build/Dockerfile.ubi), repo at /repo.
# usage: build-image.sh <stock dump> <mujina-minerd> <mujina-ui> <version> <outdir>
set -euo pipefail
R=/repo
dump=$1 mj=$2 ui=$3 ver=$4 out=$5
W=$(mktemp -d)
MiB=$((1024 * 1024))

cut_part() { python3 -c "import sys; f=open(sys.argv[1],'rb'); f.seek(int(sys.argv[2],0)); sys.stdout.buffer.write(f.read(int(sys.argv[3],0)))" "$dump" "$1" "$2" > "$3"; }
pad() { python3 -c "import sys; d=open(sys.argv[1],'rb').read(); n=int(sys.argv[2]); assert len(d)<=n, (len(d), n); open(sys.argv[1],'wb').write(d+b'\xff'*(n-len(d)))" "$1" "$2"; }

[ "$(stat -c %s "$dump")" = $((256 * MiB)) ] || { echo "not a 256 MiB NAND dump: $dump"; exit 1; }
cut_part 0x500000 0x80000 $W/env_stock.bin
cut_part 0xa00000 0x800000 $W/linux_stock.bin
cut_part 0x1200000 0x3000000 $W/rootfs_stock.bin

echo "== env"
python3 $R/firmware/mkenv.py $W/env_stock.bin $W/env.bin "bootcmd=k230_usb_up && k230_boot auto linux"

echo "== linux (device tree)"
python3 $R/scripts/k230_linux_part.py unpack $W/linux_stock.bin $W/lp > /dev/null
dtc -q -I dtb -O dts $W/lp/img2.bin -o $W/stock.dts
python3 $R/firmware/dt_mujina.py $W/stock.dts $W/mujina.dts
dtc -q -I dts -O dtb $W/mujina.dts -o $W/mujina.dtb
python3 $R/scripts/k230_linux_part.py pack $W/lp $W/linux.bin --dtb $W/mujina.dtb

echo "== rootfs"
ubireader_extract_files -k -o $W/rfs $W/rootfs_stock.bin > /dev/null
T=$(echo $W/rfs/*/ubi_rootfs_part)
grep -q Avalon_Mini3_release_2025022401 $T/etc/version/release_version 2>/dev/null ||
	{ echo "rootfs is not stock Avalon_Mini3_release_2025022401 (found: $(cat $T/etc/version/release_version 2>/dev/null))"; exit 1; }
$R/build/rootfs_mod.sh $T "${ROOT_PASSWORD:-mujina}"
install -m 755 $R/firmware/rootfs/rcS $T/etc/init.d/rcS
# SSH: static Dropbear (build/dropbear/build.sh).
DB=$R/build/out/dropbear/dropbearmulti
[ -x $DB ] || { echo "missing $DB: run build/dropbear/build.sh first"; exit 1; }
install -m 755 $DB $T/usr/sbin/dropbearmulti
ln -sf dropbearmulti $T/usr/sbin/dropbear
ln -sf dropbearmulti $T/usr/sbin/dropbearkey
ln -sf ../sbin/dropbearmulti $T/usr/bin/scp
install -m 755 $R/firmware/rootfs/mujina-report $T/usr/bin/mujina-report
echo "avalon-mini-mujina $ver" > $T/etc/avalon-mini-mujina-release
$R/build/ubi_rebuild.sh $T $W/rootfs.bin
pad $W/rootfs.bin $((48 * MiB))

echo "== app"
A=$W/app/tree
install -d -m 755 $A/mujina/bin
install -m 755 "$mj" $A/mujina/bin/mujina-minerd
install -m 755 "$ui" $A/mujina/bin/mujina-ui
install -m 755 $R/firmware/app/mujina/start.sh $A/mujina/start.sh
echo "$ver" > $A/mujina/VERSION
mkfs.ubifs -r $A -m 2048 -e 126976 -c 82 -x zlib -f 8 -k r5 -l 4 -j 1142784 -p 1 -o $W/app.ubifs -F
printf '[ubi_app_part]\nmode=ubi\nimage=%s\nvol_type=dynamic\nvol_id=0\nvol_name=ubi_app_part\nvol_alignment=1\nvol_size=10539008\n' $W/app.ubifs > $W/app.ini
ubinize -o $W/app.bin -p 131072 -m 2048 -s 2048 -O 2048 -x 1 -Q 434056058 $W/app.ini
pad $W/app.bin $((12 * MiB))

echo "== image"
name=avalon-mini-mujina-$ver
mkdir -p $out
cp $W/env.bin $out/$name-uboot_env.bin
cp $W/linux.bin $out/$name-linux.bin
cp $W/rootfs.bin $out/$name-rootfs_ubi.bin
cp $W/app.bin $out/$name-app_ubi.bin
python3 $R/firmware/kdimg.py $out/$name.kdimg "$name" \
	uboot_env_a:0x500000:0x80000:$W/env.bin \
	uboot_env_b:0x580000:0x80000:$W/env.bin \
	linux:0xa00000:0x800000:$W/linux.bin \
	rootfs_ubi:0x1200000:0x3000000:$W/rootfs.bin \
	app_ubi:0x4200000:0xc00000:$W/app.bin
(cd $out && sha256sum $name.kdimg $name-uboot_env.bin $name-linux.bin $name-rootfs_ubi.bin $name-app_ubi.bin > $name.SHA256SUMS && cat $name.SHA256SUMS)
