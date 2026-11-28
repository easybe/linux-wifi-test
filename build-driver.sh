#!/bin/sh
# Builds only the rtl8xxxu module and packs it into out/rtl8xxxu.cpio.gz.
# run-vm.sh appends this archive to the initramfs, so a driver change
# needs neither a kernel nor a rootfs rebuild.
# Run build-kernel.sh once before.

set -eu

cd "$(dirname "$0")"
mkdir -p out

docker exec -i rtl8xxxu-build sh -eu <<'SCRIPT'
dir=drivers/net/wireless/realtek/rtl8xxxu
make -C /src/linux O=/build CC="ccache gcc" HOSTCC="ccache gcc" LOCALVERSION= \
    -j"$(nproc)" "$dir/rtl8xxxu.ko"

staging=$(mktemp -d)
mkdir -p "$staging/lib/modules"
cp "/build/$dir/rtl8xxxu.ko" "$staging/lib/modules/"
cd "$staging"
find . | cpio -o -H newc --quiet | gzip > /work/out/rtl8xxxu.cpio.gz
rm -rf "$staging"
SCRIPT

echo "Driver: out/rtl8xxxu.cpio.gz"
