#!/bin/bash
# Build an avalon-mini-mujina firmware image from source, in Docker.
#
#   build/build-all.sh <stock NAND dump> <version>
#
# Fetches mujina (Schnitzel/mujina, avalon-mini3) and mujina-ui
# (RY3T/mujina-ui, settings) into build/src, cross-builds them and Dropbear
# as static riscv64 binaries, and writes
# firmware/out/avalon-mini-mujina-<version>.kdimg.
#
# MUJINA_SRC / MUJINA_UI_SRC use existing checkouts instead.
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
[ $# -eq 2 ] || { sed -n 2,11p "$0"; exit 1; }
dump=$1 ver=$2
SRC=$R/build/src
OUT=$R/build/out

fetch() { # dir url branch
	if [ -d "$1/.git" ]; then
		git -C "$1" fetch -q origin "$3" && git -C "$1" checkout -q FETCH_HEAD
	else
		git clone -q --branch "$3" "$2" "$1"
	fi
	echo "  $(basename "$1"): $(git -C "$1" log --oneline -1)"
}

echo "== sources"
mkdir -p "$SRC" "$OUT/mujina" "$OUT/dropbear"
MJ=${MUJINA_SRC:-$SRC/mujina}
UI=${MUJINA_UI_SRC:-$SRC/mujina-ui}
[ -n "${MUJINA_SRC:-}" ] || fetch "$MJ" https://github.com/Schnitzel/mujina.git avalon-mini3
[ -n "${MUJINA_UI_SRC:-}" ] || fetch "$UI" https://github.com/RY3T/mujina-ui.git settings

echo "== cross-build image"
docker build -q -t mujina-cross -f "$R/build/mujina-cross/Dockerfile" "$R/build/mujina-cross" > /dev/null

echo "== mujina-minerd"
docker run --rm -v "$MJ":/src -v mujina-cargo:/usr/local/cargo/registry -v mujina-target:/src/target \
	-v "$R/build/mujina-cross/build.sh":/build.sh:ro mujina-cross /build.sh 2>&1 | grep -E "^error|Finished"
docker run --rm -v mujina-target:/t -v "$OUT/mujina":/o mujina-cross \
	cp /t/riscv64gc-unknown-linux-musl/release/mujina-minerd /o/

echo "== mujina-ui"
docker run --rm -v "$UI":/src -v mujina-cargo:/usr/local/cargo/registry -v mujina-ui-target:/src/target -w /src \
	mujina-cross cargo zigbuild --release --target riscv64gc-unknown-linux-musl 2>&1 | grep -E "^error|Finished"
docker run --rm -v mujina-ui-target:/t -v "$OUT/mujina":/o mujina-cross \
	cp /t/riscv64gc-unknown-linux-musl/release/mujina-ui /o/

echo "== dropbear"
docker run --rm -v "$R/build/dropbear":/b:ro -v "$OUT/dropbear":/out mujina-cross /b/build.sh | tail -1

echo "== image"
"$R/firmware/build.sh" "$dump" "$OUT/mujina/mujina-minerd" "$OUT/mujina/mujina-ui" "$ver"
