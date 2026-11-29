#!/bin/bash
# Build an avalon-mini-mujina firmware image.
# usage: firmware/build.sh <stock NAND dump> <mujina-minerd> <mujina-ui> <version>
#   stock dump: from tools/k230_dump.py (Avalon_Mini3_release_2025022401)
#   binaries:   static riscv64 musl builds (build/mujina-cross)
# Output: firmware/out/avalon-mini-mujina-<version>.kdimg (+ partitions, SHA256SUMS)
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
[ $# -eq 4 ] || { sed -n 2,6p "$0"; exit 1; }
abs() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
dump=$(abs "$1") mj=$(abs "$2") ui=$(abs "$3") ver=$4
docker build -q -t k230-ubi -f "$R/build/Dockerfile.ubi" "$R/build" > /dev/null
mkdir -p "$R/firmware/out"
docker run --rm -v "$R":/repo:ro -v "$R/firmware/out":/out \
	-v "$dump":/in/dump.bin:ro -v "$mj":/in/mujina-minerd:ro -v "$ui":/in/mujina-ui:ro \
	-e ROOT_PASSWORD="${ROOT_PASSWORD:-mujina}" \
	k230-ubi /repo/firmware/build-image.sh /in/dump.bin /in/mujina-minerd /in/mujina-ui "$ver" /out
# Check the image the way k230-flash will read it.
PY=${PYTHON:-$R/tools/venv/bin/python}
"$PY" - "$R/firmware/out/avalon-mini-mujina-$ver.kdimg" <<'PYEOF'
import sys
from k230_flash.kdimage import KburnKdImage
img = KburnKdImage(sys.argv[1])
items = img.items()
assert items, "k230-flash could not parse the image"
for it in items:
    img.verify_part_sha256(it)
    print(f"  {it.partName:12s} @0x{it.partOffset:08x} {it.partSize >> 10:6d} KiB, content {it.partContentSize} B, sha256 ok")
print("k230-flash parses the image; all partition hashes verify")
PYEOF
