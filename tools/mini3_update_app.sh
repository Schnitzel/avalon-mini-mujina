#!/bin/bash
# Replace a running Mini 3's app partition (mujina-minerd, mujina-ui,
# start.sh) over SSH, without USB.
#
#   tools/mini3_update_app.sh <miner-ip> firmware/out/avalon-mini-mujina-<ver>-app_ubi.bin
#
# The app volume is built nearly full and UBIFS budgets writes uncompressed,
# so binaries cannot be copied over in place; this rewrites the whole volume
# with ubiformat. Mining stops for about a minute; settings in /data stay.
# SSH options (a key, a known_hosts file) can be passed in $SSH_OPTS.
set -euo pipefail
[ $# -eq 2 ] || { sed -n 2,10p "$0"; exit 1; }
host=$1 img=$2
EB=131072
# The volume's content ends where the 0xFF padding starts; send whole eraseblocks.
used=$(python3 - "$img" <<'EOF'
import sys
d = open(sys.argv[1], "rb").read()
end = len(d.rstrip(b"\xff"))
print(-(-end // 131072) * 131072)
EOF
)
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
head -c "$used" "$img" > "$tmp"
sum=$(shasum -a 256 "$tmp" | cut -c1-64)
echo "app image: $((used / EB)) eraseblocks, sha256 ${sum:0:16}"

ssh_() { ssh ${SSH_OPTS:-} -o BatchMode=yes "root@$host" "$@"; }
scp ${SSH_OPTS:-} -O -q "$tmp" "root@$host:/tmp/app.ubi"
ssh_ "sha256sum /tmp/app.ubi" | grep -q "^$sum" || { echo "upload corrupted"; exit 1; }

ssh_ 'set -e
cd /
kill -9 $(ps | awk "/start.sh/ && !/awk/ {print \$1}") 2>/dev/null || true
killall mujina-minerd 2>/dev/null || true
for i in $(seq 30); do pidof mujina-minerd >/dev/null || break; sleep 1; done
killall mujina-ui 2>/dev/null || true
sleep 1
i2ctransfer -f -y 0 w2@0x2c 0x02 0x00
echo "PSU $(i2ctransfer -f -y 0 w1@0x2c 0x02 r1)"
umount /mntapp
ubidetach -d 1
ubiformat /dev/mtd9 -y -q -f /tmp/app.ubi
ubiattach /dev/ubi_ctrl -m 9 >/dev/null
mount -t ubifs /dev/ubi1_0 /mntapp
rm /tmp/app.ubi
echo "installed $(cat /mntapp/mujina/VERSION)"
sha256sum /mntapp/mujina/bin/* | cut -c1-16
setsid /mntapp/mujina/start.sh </dev/null >/dev/null 2>&1 &
sleep 2
pidof mujina-minerd >/dev/null && echo "mujina started"'
