#!/bin/sh
# Builds the VM initramfs from Debian packages and writes it to
# out/ARCH/initramfs.cpio.gz. ARCH selects the architecture, see arch.sh.

set -eu

cd "$(dirname "$0")"
. ./arch.sh

docker build --build-arg ARCH="$ARCH" --output type=local,dest="$OUT" rootfs
echo "Initramfs: $OUT/initramfs.cpio.gz"
