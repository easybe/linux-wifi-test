#!/bin/sh
# Builds the kernel in the build container and copies it to out/ARCH/.
# Also builds the drivers of all VMs with build-driver.sh.
# ARCH selects the architecture, see arch.sh.
# Needs the build container, see init.sh.

set -eu

cd "$(dirname "$0")"
. ./arch.sh
mkdir -p "$OUT"

docker exec -i -e KERNEL_ARCH="$KERNEL_ARCH" \
    -e CROSS_COMPILE="$CROSS_COMPILE" -e BUILD_DIR="$BUILD_DIR" \
    -e DEFCONFIG="$KERNEL_DEFCONFIG" -e TARGET="$KERNEL_TARGET" \
    -e FILE="$KERNEL_FILE" -e IMAGE="/work/$KERNEL_IMAGE" \
    rtl8xxxu-build sh -eu <<'SCRIPT'
if [ ! -f /src/linux/Makefile ]; then
    echo "No Linux source in /src/linux. Recreate the container with" \
        "LINUX_SRC set, see init.sh." >&2
    exit 1
fi

# Every make call uses the same CC. A different CC would change the config.
mk() {
    make -C /src/linux O="$BUILD_DIR" ARCH="$KERNEL_ARCH" \
        CROSS_COMPILE="$CROSS_COMPILE" CC="ccache ${CROSS_COMPILE}gcc" \
        HOSTCC="ccache gcc" LOCALVERSION= "$@"
}

mk "$DEFCONFIG"
# merge_config.sh writes temporary files to the current directory. The
# Linux source is read-only.
cd "$BUILD_DIR"
/src/linux/scripts/kconfig/merge_config.sh -m -O "$BUILD_DIR" \
    "$BUILD_DIR/.config" /work/kernel.config
mk olddefconfig

# merge_config.sh only warns about options that did not stick.
missing=$(grep -E '^(CONFIG_|# CONFIG_)' /work/kernel.config | while read -r line; do
    grep -qxF "$line" "$BUILD_DIR/.config" || echo "$line"
done)
if [ -n "$missing" ]; then
    echo "Options missing in .config:"
    echo "$missing"
    exit 1
fi

mk -j"$(nproc)" "$TARGET"
cp "$BUILD_DIR/$FILE" "$IMAGE"
ccache -s
SCRIPT

echo "Kernel: $KERNEL_IMAGE"

# A new kernel needs new driver modules. This builds the driver under test
# and the drivers of the peer and the sniffer, see run-vm.sh.
# The peer and the sniffer use the driver of the working tree, so with
# COMMIT, the driver under test does not count as built for them.
./build-driver.sh
built=" "
if [ -z "${COMMIT:-}" ]; then
    built=" ${DRIVER:-rtl8xxxu} "
fi
for driver in "${PEER_DRIVER:-ath9k_htc}" "${SNIFFER_DRIVER:-ath9k_htc}"; do
    case $built in
    *" $driver "*) continue ;;
    esac
    DRIVER=$driver COMMIT= ./build-driver.sh
    built="$built$driver "
done
