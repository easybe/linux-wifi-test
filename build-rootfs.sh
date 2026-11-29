#!/bin/sh
# Builds the VM initramfs and writes it to out/ARCH/initramfs.cpio.gz.
# ARCH selects the architecture, see arch.sh. The arm64 rootfs is Alpine
# Linux. Alpine has no big-endian PowerPC port, so the ppc64 rootfs is
# Debian from the ports archive.

set -eu

cd "$(dirname "$0")"
. ./arch.sh

case $ARCH in
arm64)
    docker build --platform linux/arm64 --output type=local,dest="$OUT" \
        rootfs
    ;;
ppc64)
    docker build -f rootfs/Dockerfile.ppc64 --output type=local,dest="$OUT" \
        rootfs
    ;;
esac
echo "Initramfs: $OUT/initramfs.cpio.gz"
