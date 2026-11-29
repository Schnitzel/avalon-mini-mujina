FROM rust:1.91-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends python3-pip pkg-config && rm -rf /var/lib/apt/lists/* \
 && pip3 install --break-system-packages ziglang==0.13.0 \
 && cargo install --locked cargo-zigbuild@0.19.8 \
 && rustup target add riscv64gc-unknown-linux-musl
COPY libudev_stub.c /opt/udev/libudev_stub.c
RUN cd /opt/udev && python3 -m ziglang cc -target riscv64-linux-musl -O2 -c libudev_stub.c -o libudev_stub.o \
 && python3 -m ziglang ar rcs libudev.a libudev_stub.o \
 && printf 'prefix=/opt/udev\nlibdir=/opt/udev\nincludedir=/opt/udev\nName: libudev\nDescription: stub\nVersion: 252\nLibs: -L/opt/udev -ludev\nCflags:\n' > /opt/udev/libudev.pc
ENV PKG_CONFIG_ALLOW_CROSS=1 PKG_CONFIG_PATH=/opt/udev CARGO_HOME=/usr/local/cargo
