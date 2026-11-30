#!/bin/bash
# Build an avalon-mini-mujina firmware image from source, in Docker.
#
#   build/build-all.sh <stock NAND dump> <version>
#
# Fetches mujina (Schnitzel/mujina) and mujina-ui (RY3T/mujina-ui) at the
# release tag into build/src, cross-builds them and Dropbear as static
# riscv64 binaries, and writes firmware/out/avalon-mini-mujina-<version>.kdimg.
#
# SOURCE_REF picks another tag or branch of both (e.g. avalon-mini3 and
# settings for the development branches: MUJINA_REF / MUJINA_UI_REF);
# MUJINA_SRC / MUJINA_UI_SRC use existing checkouts instead.
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
[ $# -eq 2 ] || { sed -n 2,12p "$0"; exit 1; }
dump=$1 ver=$2
SRC=$R/build/src
OUT=$R/build/out

# The source tags this release was built and tested from.
TAG=avalon-mini-mujina-v0.3.0
MUJINA_REF=${MUJINA_REF:-${SOURCE_REF:-$TAG}}
MUJINA_UI_REF=${MUJINA_UI_REF:-${SOURCE_REF:-$TAG}}

fetch() { # dir url ref (tag or branch)
	[ -d "$1/.git" ] || git clone -q "$2" "$1"
	git -C "$1" fetch -q --force --tags origin "$3" && git -C "$1" checkout -q FETCH_HEAD
	echo "  $(basename "$1") $3: $(git -C "$1" log --oneline -1)"
}

echo "== sources"
mkdir -p "$SRC" "$OUT/mujina" "$OUT/dropbear"
MJ=${MUJINA_SRC:-$SRC/mujina}
UI=${MUJINA_UI_SRC:-$SRC/mujina-ui}
[ -n "${MUJINA_SRC:-}" ] || fetch "$MJ" https://github.com/Schnitzel/mujina.git "$MUJINA_REF"
[ -n "${MUJINA_UI_SRC:-}" ] || fetch "$UI" https://github.com/RY3T/mujina-ui.git "$MUJINA_UI_REF"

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
