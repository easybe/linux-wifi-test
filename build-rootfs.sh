#!/bin/sh
# Builds the VM initramfs and writes it to out/initramfs.cpio.gz.

set -eu

cd "$(dirname "$0")"
docker build --platform linux/arm64 --output type=local,dest=out rootfs
echo "Initramfs: out/initramfs.cpio.gz"
