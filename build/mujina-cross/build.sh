#!/bin/bash
# Static riscv64 musl build of mujina-minerd for the Avalon Mini 3.
set -e
cd /src
PKG_CONFIG_ALL_STATIC=1 cargo zigbuild --release --target riscv64gc-unknown-linux-musl --bin mujina-minerd "$@"
ls -la target/riscv64gc-unknown-linux-musl/release/mujina-minerd
