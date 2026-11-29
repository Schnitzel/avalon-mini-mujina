#!/bin/bash
# Static riscv64 musl build of Dropbear (SSH server, scp) for the Avalon Mini 3.
# The stock root file system has no SSH server.
#
#   docker run --rm -v "$PWD/build/dropbear":/b -v "$PWD/build/out/dropbear":/out \
#       mujina-cross /b/build.sh
set -euo pipefail
VER=2024.86
SHA=e78936dffc395f2e0db099321d6be659190966b99712b55c530dd0a1822e0a5e
cd /tmp
curl -sSfLO "https://matt.ucc.asn.au/dropbear/releases/dropbear-$VER.tar.bz2"
echo "$SHA  dropbear-$VER.tar.bz2" | sha256sum -c -
tar xjf "dropbear-$VER.tar.bz2"
cd "dropbear-$VER"

for t in cc ar ranlib; do
	printf '#!/bin/sh\nexec python3 -m ziglang %s %s "$@"\n' "$t" \
		"$([ $t = cc ] && echo '-target riscv64-linux-musl')" > /usr/local/bin/z$t
	chmod +x /usr/local/bin/z$t
done

# Ed25519 and ECDSA host keys only, no X11 or agent forwarding, and the
# Mini 3's dropbearkey host keys live on /data.
cat > localoptions.h <<'EOF'
#define DROPBEAR_DSS 0
#define DROPBEAR_X11FWD 0
#define DROPBEAR_SVR_AGENTFWD 0
#define ED25519_PRIV_FILENAME "/data/dropbear/dropbear_ed25519_host_key"
#define ECDSA_PRIV_FILENAME "/data/dropbear/dropbear_ecdsa_host_key"
#define RSA_PRIV_FILENAME "/data/dropbear/dropbear_rsa_host_key"
#define DEFAULT_PATH "/usr/bin:/bin:/usr/sbin:/sbin"
EOF

CC=zcc AR=zar RANLIB=zranlib CFLAGS=-Os LDFLAGS=-s ./configure --host=riscv64-linux-musl \
	--disable-zlib --disable-lastlog --disable-utmp --disable-utmpx \
	--disable-wtmp --disable-wtmpx --disable-pututline --disable-pututxline \
	--disable-syslog >/dev/null
make -j"$(nproc)" PROGRAMS="dropbear dropbearkey scp" MULTI=1 STATIC=1 \
	CC=zcc AR=zar RANLIB=zranlib >/dev/null
cp dropbearmulti /out/dropbearmulti
ls -la /out/dropbearmulti
